# PRD - Multi-Tenant FastAPI Backend

## Problem Statement
CTO Devam Notu - Production-hardened FastAPI backend v3.0.0 with bug fixes, GitHub CI/CD workflows, and deploy verification.

## Architecture
- **Backend**: FastAPI (Python) on Railway/Render
- **Frontend**: React (CRA/CRACO) on Vercel
- **Database**: MongoDB Atlas (motor async driver)
- **DNS**: GoDaddy
- **CI/CD**: GitHub Actions

## User Personas
- **CTO/DevOps**: Manages deployment pipelines, monitors health
- **Developers**: Build multi-tenant site features
- **Tenants**: Each domain gets its own site config

## Core Requirements (Static)
- Multi-tenant site management (CRUD)
- Rate limiting per IP
- Health/version/db-check monitoring endpoints
- JSON structured logging
- CI/CD with automated testing and deploy verification

## What's Been Implemented
### 2026-02-20
- **server.py v3.0.0** - Full production-hardened backend
  - Bug Fix: Rate limiter single-count (was double-counting)
  - Bug Fix: ping_mongo() None client guard
  - Bug Fix: `if db is None` instead of `if not db` (motor compatibility)
  - Health/version/db-check at both root and /api prefix
  - Multi-tenant sites CRUD API
  - In-memory rate limiter with proper headers
  - JSON structured logging
  - Global exception handler
- **GitHub Actions Workflows**
  - backend-test.yml: pytest + smoke test fallback
  - frontend-build.yml: yarn install + build
  - deploy-verify.yml: Frontend/Backend URL verification with markdown report
- **Testing**: 94.4% pass rate (17/18 tests)

## Prioritized Backlog
### P0 (Critical)
- None currently

### P1 (High)
- GitHub Secrets/Variables setup for FRONTEND_URL, BACKEND_URL
- Admin UI for multi-tenant site management

### P2 (Medium)
- Redis-backed rate limiter for horizontal scaling
- Per-domain rate limiting (monetizable feature)
- API authentication (JWT/OAuth)
- Site-specific theme/config management

### Next Tasks
1. Push to GitHub and configure Actions secrets
2. Verify workflows run on first push
3. Build admin dashboard for site management
4. Add authentication layer
