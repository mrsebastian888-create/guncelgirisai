"""
Backend API Testing for Multi-tenant FastAPI v3.0.0
Tests all endpoints, rate limiting, and CRUD operations.
"""

import requests
import json
import time
import sys
from datetime import datetime
from typing import Dict, Any, Tuple

# Use the public endpoint from frontend/.env
BASE_URL = "https://cto-devam.preview.emergentagent.com"

class BackendAPITester:
    def __init__(self, base_url: str = BASE_URL):
        self.base_url = base_url
        self.tests_run = 0
        self.tests_passed = 0
        self.test_results = []
        
    def run_test(self, name: str, method: str, endpoint: str, expected_status: int, 
                 data: Dict = None, check_headers: list = None) -> Tuple[bool, Dict]:
        """Run a single API test and track results"""
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        headers = {'Content-Type': 'application/json'}
        
        self.tests_run += 1
        print(f"\n🔍 Testing {name}...")
        print(f"   URL: {url}")
        
        try:
            if method == 'GET':
                response = requests.get(url, headers=headers, timeout=10)
            elif method == 'POST':
                response = requests.post(url, json=data, headers=headers, timeout=10)
            elif method == 'DELETE':
                response = requests.delete(url, headers=headers, timeout=10)
            else:
                raise ValueError(f"Unsupported method: {method}")
            
            # Check status code
            status_match = response.status_code == expected_status
            response_data = {}
            
            try:
                response_data = response.json() if response.content else {}
            except json.JSONDecodeError:
                response_data = {"raw_response": response.text}
            
            # Check required headers if specified
            header_checks_passed = True
            if check_headers:
                for header in check_headers:
                    if header not in response.headers:
                        print(f"   ❌ Missing header: {header}")
                        header_checks_passed = False
                    else:
                        print(f"   ✅ Header found: {header} = {response.headers[header]}")
            
            success = status_match and header_checks_passed
            
            if success:
                self.tests_passed += 1
                print(f"   ✅ Passed - Status: {response.status_code}")
                if response_data:
                    print(f"   📝 Response: {json.dumps(response_data, indent=2, default=str)[:200]}...")
            else:
                print(f"   ❌ Failed - Expected {expected_status}, got {response.status_code}")
                print(f"   📝 Response: {json.dumps(response_data, indent=2, default=str)[:200]}...")
            
            # Store test result
            self.test_results.append({
                "name": name,
                "method": method,
                "endpoint": endpoint,
                "expected_status": expected_status,
                "actual_status": response.status_code,
                "success": success,
                "response_data": response_data,
                "headers": dict(response.headers) if check_headers else {}
            })
            
            return success, response_data
            
        except Exception as e:
            print(f"   ❌ Failed - Error: {str(e)}")
            self.test_results.append({
                "name": name,
                "method": method,
                "endpoint": endpoint,
                "expected_status": expected_status,
                "actual_status": None,
                "success": False,
                "error": str(e)
            })
            return False, {}
    
    def test_health_endpoints(self):
        """Test health, version, and db-check endpoints"""
        print("\n=== TESTING HEALTH/MONITORING ENDPOINTS ===")
        
        # Test /api/health
        success, data = self.run_test("Health Check", "GET", "/api/health", 200)
        if success:
            expected_fields = ["status", "version", "mongo", "timestamp"]
            for field in expected_fields:
                if field not in data:
                    print(f"   ❌ Missing field in health response: {field}")
                else:
                    print(f"   ✅ Field present: {field} = {data[field]}")
        
        # Test /api/version
        self.run_test("Version Check", "GET", "/api/version", 200)
        
        # Test /api/db-check
        self.run_test("DB Check", "GET", "/api/db-check", 200)
        
        # Test root endpoint
        self.run_test("Root API", "GET", "/api/", 200)
        
        # Also test endpoints without /api prefix (should be available)
        self.run_test("Root Health", "GET", "/health", 200)
        self.run_test("Root Version", "GET", "/version", 200)
        self.run_test("Root DB Check", "GET", "/db-check", 200)
    
    def test_status_crud(self):
        """Test status checks CRUD operations"""
        print("\n=== TESTING STATUS CHECKS CRUD ===")
        
        # Create a status check
        test_data = {"client_name": f"test_client_{int(time.time())}"}
        success, created_status = self.run_test(
            "Create Status Check", "POST", "/api/status", 200, data=test_data
        )
        
        if success and "id" in created_status:
            print(f"   ✅ Status check created with ID: {created_status['id']}")
            
            # Get all status checks
            success, status_list = self.run_test("Get Status Checks", "GET", "/api/status", 200)
            if success and isinstance(status_list, list):
                print(f"   ✅ Retrieved {len(status_list)} status checks")
                # Verify our created status is in the list
                found = any(s.get("id") == created_status["id"] for s in status_list)
                if found:
                    print(f"   ✅ Created status check found in list")
                else:
                    print(f"   ❌ Created status check NOT found in list")
        else:
            print(f"   ❌ Failed to create status check or missing ID")
    
    def test_sites_crud(self):
        """Test multi-tenant sites CRUD operations"""
        print("\n=== TESTING SITES CRUD ===")
        
        # Create a site
        test_domain = f"test-site-{int(time.time())}.com"
        site_data = {
            "domain": test_domain,
            "display_name": "Test Site",
            "theme": "dark"
        }
        success, created_site = self.run_test(
            "Create Site", "POST", "/api/sites", 200, data=site_data
        )
        
        if success and "id" in created_site:
            print(f"   ✅ Site created with ID: {created_site['id']}")
            
            # Get all sites
            success, sites_list = self.run_test("Get All Sites", "GET", "/api/sites", 200)
            if success and isinstance(sites_list, list):
                print(f"   ✅ Retrieved {len(sites_list)} sites")
            
            # Get specific site by domain
            success, specific_site = self.run_test(
                "Get Site by Domain", "GET", f"/api/sites/{test_domain}", 200
            )
            if success:
                print(f"   ✅ Retrieved specific site: {specific_site.get('domain')}")
            
            # Delete the site
            success, delete_result = self.run_test(
                "Delete Site", "DELETE", f"/api/sites/{test_domain}", 200
            )
            if success:
                print(f"   ✅ Site deleted: {delete_result}")
                
                # Verify site is gone (should return 404)
                self.run_test("Verify Site Deleted", "GET", f"/api/sites/{test_domain}", 404)
        else:
            print(f"   ❌ Failed to create site or missing ID")
    
    def test_rate_limiter(self):
        """Test rate limiting functionality - ensure no double counting"""
        print("\n=== TESTING RATE LIMITER ===")
        
        # Test rate limit headers are present
        rate_limit_headers = ["X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Window"]
        success, data = self.run_test(
            "Rate Limit Headers", "GET", "/api/", 200, check_headers=rate_limit_headers
        )
        
        if success:
            # Make multiple quick requests to test rate limiting behavior
            print("\n   🔄 Testing rate limit counting (should decrease by 1 per request)...")
            remaining_values = []
            
            for i in range(5):
                response = requests.get(f"{self.base_url}/api/", timeout=5)
                if "X-RateLimit-Remaining" in response.headers:
                    remaining = int(response.headers["X-RateLimit-Remaining"])
                    remaining_values.append(remaining)
                    print(f"   Request {i+1}: Remaining = {remaining}")
                time.sleep(0.1)  # Small delay between requests
            
            # Check if remaining count decreases properly (by 1 each time, not 2)
            if len(remaining_values) >= 2:
                decrements = []
                for i in range(1, len(remaining_values)):
                    decrement = remaining_values[i-1] - remaining_values[i]
                    decrements.append(decrement)
                    print(f"   Decrement from request {i} to {i+1}: {decrement}")
                
                # All decrements should be 1 (not 2, which was the bug)
                if all(d == 1 for d in decrements):
                    print("   ✅ Rate limiter counting correctly (decrements by 1)")
                    self.tests_passed += 1
                else:
                    print("   ❌ Rate limiter may be double-counting (decrements not 1)")
                self.tests_run += 1
    
    def test_error_handling(self):
        """Test global exception handler and error responses"""
        print("\n=== TESTING ERROR HANDLING ===")
        
        # Test 404 endpoints
        self.run_test("404 Error", "GET", "/api/nonexistent", 404)
        
        # Test invalid site lookup
        self.run_test("Site Not Found", "GET", "/api/sites/nonexistent-domain.com", 404)
        
        # Test invalid JSON (if applicable)
        try:
            response = requests.post(
                f"{self.base_url}/api/status", 
                data="invalid json", 
                headers={'Content-Type': 'application/json'},
                timeout=5
            )
            print(f"   📝 Invalid JSON test - Status: {response.status_code}")
        except Exception as e:
            print(f"   📝 Invalid JSON test failed with error: {e}")
    
    def print_summary(self):
        """Print test summary"""
        print(f"\n{'='*50}")
        print(f"📊 BACKEND API TEST SUMMARY")
        print(f"{'='*50}")
        print(f"Tests Run: {self.tests_run}")
        print(f"Tests Passed: {self.tests_passed}")
        print(f"Success Rate: {(self.tests_passed/self.tests_run*100) if self.tests_run > 0 else 0:.1f}%")
        
        # Show failed tests
        failed_tests = [r for r in self.test_results if not r.get("success", False)]
        if failed_tests:
            print(f"\n❌ FAILED TESTS ({len(failed_tests)}):")
            for test in failed_tests:
                error_msg = test.get('error', f"Status {test.get('actual_status')} != {test['expected_status']}")
                print(f"   • {test['name']}: {error_msg}")
        
        return self.tests_passed, self.tests_run


def main():
    """Main test execution"""
    print(f"🚀 Starting Backend API Tests")
    print(f"Backend URL: {BASE_URL}")
    print(f"Timestamp: {datetime.now().isoformat()}")
    
    tester = BackendAPITester()
    
    # Run all test suites
    tester.test_health_endpoints()
    tester.test_status_crud()
    tester.test_sites_crud()
    tester.test_rate_limiter()
    tester.test_error_handling()
    
    # Print summary
    passed, total = tester.print_summary()
    
    # Return exit code
    return 0 if passed == total else 1

if __name__ == "__main__":
    sys.exit(main())