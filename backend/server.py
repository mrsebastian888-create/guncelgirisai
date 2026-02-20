"""
Multi-tenant FastAPI Backend - Version 3.0.0
Production-hardened with rate limiting, health checks, JSON logging.
"""

from fastapi import FastAPI, APIRouter, Request, HTTPException
from fastapi.responses import JSONResponse
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
import json
import time
from pathlib import Path
from pydantic import BaseModel, Field, ConfigDict
from typing import List, Optional, Dict
import uuid
from datetime import datetime, timezone
from collections import defaultdict

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
VERSION = "3.0.0"
ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

RATE_LIMIT_REQUESTS = int(os.environ.get("RATE_LIMIT_REQUESTS", "60"))
RATE_LIMIT_WINDOW = int(os.environ.get("RATE_LIMIT_WINDOW", "60"))

# ---------------------------------------------------------------------------
# JSON Logging
# ---------------------------------------------------------------------------
class JSONFormatter(logging.Formatter):
    def format(self, record):
        log_obj = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info and record.exc_info[0]:
            log_obj["exception"] = self.formatException(record.exc_info)
        return json.dumps(log_obj)

handler = logging.StreamHandler()
handler.setFormatter(JSONFormatter())
logging.basicConfig(level=logging.INFO, handlers=[handler])
logger = logging.getLogger("server")

# ---------------------------------------------------------------------------
# MongoDB
# ---------------------------------------------------------------------------
mongo_url = os.environ.get("MONGO_URL")
client: Optional[AsyncIOMotorClient] = None
db = None

if mongo_url:
    client = AsyncIOMotorClient(mongo_url)
    db = client[os.environ.get("DB_NAME", "test_database")]
else:
    logger.warning("MONGO_URL not set – running without database")


async def ping_mongo() -> tuple:
    """Return (ok: bool, latency_ms: float). BUG-FIX: guard against client being None."""
    if not client:
        return False, 0
    try:
        t0 = time.monotonic()
        await client.admin.command("ping")
        latency = round((time.monotonic() - t0) * 1000, 2)
        return True, latency
    except Exception as exc:
        logger.error("MongoDB ping failed: %s", exc)
        return False, 0

# ---------------------------------------------------------------------------
# In-memory Rate Limiter
# ---------------------------------------------------------------------------
class RateLimiter:
    """Simple sliding-window rate limiter per IP."""

    def __init__(self, max_requests: int, window_seconds: int):
        self.max_requests = max_requests
        self.window = window_seconds
        self._hits: Dict[str, list] = defaultdict(list)

    def is_allowed(self, key: str) -> tuple:
        """Return (allowed: bool, remaining: int)."""
        now = time.monotonic()
        bucket = self._hits[key]
        # Prune expired entries
        bucket[:] = [t for t in bucket if now - t < self.window]
        remaining = max(0, self.max_requests - len(bucket))
        if len(bucket) >= self.max_requests:
            return False, 0
        bucket.append(now)
        remaining = max(0, self.max_requests - len(bucket))
        return True, remaining

rate_limiter = RateLimiter(RATE_LIMIT_REQUESTS, RATE_LIMIT_WINDOW)

# ---------------------------------------------------------------------------
# App & Router
# ---------------------------------------------------------------------------
app = FastAPI(title="Multi-Tenant Backend", version=VERSION)
api_router = APIRouter(prefix="/api")

# ---------------------------------------------------------------------------
# Middleware – request logging + rate limiting
# BUG-FIX: is_allowed() is called ONCE; the returned remaining value is reused
#           for the response header instead of calling is_allowed() a second time.
# ---------------------------------------------------------------------------
@app.middleware("http")
async def request_middleware(request: Request, call_next):
    start = time.monotonic()
    client_ip = request.client.host if request.client else "unknown"
    path = request.url.path

    # Rate-limit only /api routes
    if path.startswith("/api"):
        allowed, remaining = rate_limiter.is_allowed(client_ip)
        if not allowed:
            logger.warning("Rate limit exceeded for %s on %s", client_ip, path)
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Try again later."},
                headers={
                    "X-RateLimit-Limit": str(RATE_LIMIT_REQUESTS),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Window": str(RATE_LIMIT_WINDOW),
                },
            )
    else:
        remaining = None

    response = await call_next(request)
    duration_ms = round((time.monotonic() - start) * 1000, 2)

    # Attach rate-limit headers (reuse the same remaining value – no second call)
    if remaining is not None:
        response.headers["X-RateLimit-Limit"] = str(RATE_LIMIT_REQUESTS)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        response.headers["X-RateLimit-Window"] = str(RATE_LIMIT_WINDOW)

    logger.info(
        "method=%s path=%s status=%s duration_ms=%s ip=%s",
        request.method, path, response.status_code, duration_ms, client_ip,
    )
    return response

# ---------------------------------------------------------------------------
# Global Exception Handler
# ---------------------------------------------------------------------------
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled exception on %s %s: %s", request.method, request.url.path, exc, exc_info=True)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})

# ---------------------------------------------------------------------------
# CORS
# ---------------------------------------------------------------------------
app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Pydantic Models
# ---------------------------------------------------------------------------
class StatusCheck(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    client_name: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class StatusCheckCreate(BaseModel):
    client_name: str

class SiteConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    domain: str
    display_name: str
    theme: Optional[str] = "default"
    active: bool = True
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

class SiteConfigCreate(BaseModel):
    domain: str
    display_name: str
    theme: Optional[str] = "default"

# ---------------------------------------------------------------------------
# Health / Ops Endpoints – available at both root and /api prefix
# ---------------------------------------------------------------------------
async def _health_response():
    mongo_ok, _ = await ping_mongo()
    return {
        "status": "healthy" if mongo_ok else "degraded",
        "version": VERSION,
        "mongo": "connected" if mongo_ok else "disconnected",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

async def _db_check_response():
    ok, latency = await ping_mongo()
    if not ok:
        return JSONResponse(
            status_code=503,
            content={"status": "error", "detail": "MongoDB unreachable", "latency_ms": latency},
        )
    return {"status": "ok", "latency_ms": latency}

# Root-level (direct access on Railway/Render/local)
@app.get("/health")
async def health():
    return await _health_response()

@app.get("/version")
async def version():
    return {"version": VERSION}

@app.get("/db-check")
async def db_check():
    return await _db_check_response()

# /api-prefixed (Kubernetes ingress / Vercel rewrites)
@api_router.get("/health")
async def api_health():
    return await _health_response()

@api_router.get("/version")
async def api_version():
    return {"version": VERSION}

@api_router.get("/db-check")
async def api_db_check():
    return await _db_check_response()

# ---------------------------------------------------------------------------
# API Routes – Status Checks
# ---------------------------------------------------------------------------
@api_router.get("/")
async def root():
    return {"message": "Hello World", "version": VERSION}

@api_router.post("/status", response_model=StatusCheck)
async def create_status_check(input: StatusCheckCreate):
    if db is None:
        raise HTTPException(status_code=503, detail="Database unavailable")
    status_obj = StatusCheck(**input.model_dump())
    doc = status_obj.model_dump()
    doc["timestamp"] = doc["timestamp"].isoformat()
    await db.status_checks.insert_one(doc)
    return status_obj

@api_router.get("/status", response_model=List[StatusCheck])
async def get_status_checks():
    if db is None:
        raise HTTPException(status_code=503, detail="Database unavailable")
    status_checks = await db.status_checks.find({}, {"_id": 0}).to_list(1000)
    for check in status_checks:
        if isinstance(check["timestamp"], str):
            check["timestamp"] = datetime.fromisoformat(check["timestamp"])
    return status_checks

# ---------------------------------------------------------------------------
# API Routes – Multi-tenant Sites
# ---------------------------------------------------------------------------
@api_router.post("/sites", response_model=SiteConfig)
async def create_site(input: SiteConfigCreate):
    if db is None:
        raise HTTPException(status_code=503, detail="Database unavailable")
    site = SiteConfig(**input.model_dump())
    doc = site.model_dump()
    doc["created_at"] = doc["created_at"].isoformat()
    await db.sites.insert_one(doc)
    return site

@api_router.get("/sites", response_model=List[SiteConfig])
async def list_sites():
    if db is None:
        raise HTTPException(status_code=503, detail="Database unavailable")
    sites = await db.sites.find({}, {"_id": 0}).to_list(1000)
    for s in sites:
        if isinstance(s.get("created_at"), str):
            s["created_at"] = datetime.fromisoformat(s["created_at"])
    return sites

@api_router.get("/sites/{domain}", response_model=SiteConfig)
async def get_site(domain: str):
    if db is None:
        raise HTTPException(status_code=503, detail="Database unavailable")
    site = await db.sites.find_one({"domain": domain}, {"_id": 0})
    if not site:
        raise HTTPException(status_code=404, detail="Site not found")
    if isinstance(site.get("created_at"), str):
        site["created_at"] = datetime.fromisoformat(site["created_at"])
    return site

@api_router.delete("/sites/{domain}")
async def delete_site(domain: str):
    if db is None:
        raise HTTPException(status_code=503, detail="Database unavailable")
    result = await db.sites.delete_one({"domain": domain})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Site not found")
    return {"detail": "deleted", "domain": domain}

# ---------------------------------------------------------------------------
# Include Router & Startup
# ---------------------------------------------------------------------------
app.include_router(api_router)

@app.on_event("startup")
async def startup():
    ok, latency = await ping_mongo()
    if ok:
        logger.info("MongoDB connected (ping %sms)", latency)
    else:
        logger.warning("MongoDB NOT reachable at startup")

@app.on_event("shutdown")
async def shutdown():
    if client:
        client.close()
        logger.info("MongoDB connection closed")
