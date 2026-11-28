import http.server
import json
import threading
import unittest
import urllib.request
import urllib.error

from server import Gateway, PortalError, handler_for, quota_cards, upstream_url

KEY = "test-only-key-not-a-real-credential"


class Upstream(http.server.BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *_):
        pass

    def do_GET(self):
        self.seen.append((self.path, self.headers.get("Authorization")))
        key = self.headers.get("Authorization", "").removeprefix("Bearer ")
        if key == "redirect-test-key":
            self.send_response(302)
            self.send_header("Location", "/must-not-follow")
            self.end_headers()
            return
        if self.path.endswith("/limit"):
            # Deliberately model Magpie's unsafe-for-a-public-proxy loopback fallback.
            data = {"key": "Example" if key in [KEY, "no-quota-key"] else "", "limited": True,
                    "limits": [{"period": "day", "tokenLimit": 1000, "tokensLeft": 750, "costLimit": 5, "costLeft": 4}]}
        elif key == "no-quota-key":
            self.send_response(403)
            self.end_headers()
            return
        else:
            data = {"data": [{"provider": "example", "name": "Example", "alias": "Account", "user": "private-iam-id", "windows": [
                {"name": "总积分", "limit": 4600, "amount": 4500, "remaining": 100 / 46, "unit": "credits"},
                {"name": "基础积分包", "limit": 500, "amount": 500, "unit": "credits"}]}]}
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())


class PortalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.upstream = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
        cls.thread = threading.Thread(target=cls.upstream.serve_forever, daemon=True)
        cls.thread.start()
        cls.gateway = Gateway("http://127.0.0.1:" + str(cls.upstream.server_port))
        cls.portal = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler_for(cls.gateway, {"https://portal.example.com"}))
        cls.portal_thread = threading.Thread(target=cls.portal.serve_forever, daemon=True)
        cls.portal_thread.start()
        cls.base = "http://127.0.0.1:" + str(cls.portal.server_port)

    @classmethod
    def tearDownClass(cls):
        for server in [cls.portal, cls.upstream]:
            server.shutdown()
            server.server_close()

    def request(self, path, key=None, headers=None, method="GET"):
        headers = dict(headers or {})
        if key is not None:
            headers["Authorization"] = "Bearer " + key
        try:
            return urllib.request.urlopen(urllib.request.Request(self.base + path, headers=headers, method=method))
        except urllib.error.HTTPError as e:
            return e

    def test_public_page_needs_no_management_cookie(self):
        with self.request("/") as response:
            self.assertEqual(response.status, 200)
            self.assertNotIn("Set-Cookie", response.headers)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertIn("网关 API 密钥", response.read().decode())

    def test_blank_and_query_string_keys_do_not_reach_upstream(self):
        before = len(Upstream.seen)
        for path in ["/api/query", "/api/query?key=" + KEY]:
            with self.request(path) as response:
                self.assertEqual(response.status, 401)
        self.assertEqual(before, len(Upstream.seen))

    def test_invalid_key_fails_closed_even_if_upstream_returns_200(self):
        with self.request("/api/query", "invalid-key") as response:
            self.assertEqual(response.status, 401)
            self.assertNotIn("invalid-key", response.read().decode())

    def test_correct_scoped_result_and_real_credit_arithmetic(self):
        with self.request("/api/query", KEY) as response:
            self.assertEqual(response.status, 200)
            result = json.load(response)
        self.assertEqual(result["accounts"][0]["windows"][0]["leftAmount"], 100)
        self.assertAlmostEqual(result["accounts"][0]["windows"][0]["remaining"], 100 / 46)
        self.assertNotIn("user", result["accounts"][0])
        self.assertEqual(result["limits"][0]["tokenLimit"], 1000)
        self.assertNotIn(KEY, json.dumps(result))
        self.assertTrue(all(auth == "Bearer " + KEY for _, auth in Upstream.seen[-2:]))

    def test_quota_permission_refusal_preserves_key_budget_only(self):
        with self.request("/api/query", "no-quota-key") as response:
            result = json.load(response)
        self.assertEqual(result["accounts"], [])
        self.assertIn("权限", result["quotaNotice"])
        self.assertEqual(result["limits"][0]["tokensLeft"], 750)

    def test_redirect_does_not_receive_key(self):
        before = len(Upstream.seen)
        with self.assertRaises(PortalError):
            self.gateway.query("redirect-test-key")
        self.assertEqual(len(Upstream.seen), before + 1)
        self.assertNotIn("/must-not-follow", [path for path, _ in Upstream.seen])

    def test_opaque_plugin_origin_uses_explicit_bearer_without_credentials(self):
        with self.request("/api/query", KEY, {"Origin": "null"}) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers["Access-Control-Allow-Origin"], "null")
            self.assertNotIn("Access-Control-Allow-Credentials", response.headers)
        with self.request("/api/query", headers={"Origin": "null"}, method="OPTIONS") as response:
            self.assertEqual(response.status, 204)

    def test_foreign_origin_and_arbitrary_proxy_paths_refused(self):
        with self.request("/api/query", KEY, {"Origin": "https://other.example.com"}) as response:
            self.assertEqual(response.status, 403)
        for path in ["/server.py", "/api/plugins", "/../package.json", "/api/query/other"]:
            with self.request(path, KEY) as response:
                self.assertEqual(response.status, 404)

    def test_http_upstream_not_enabled_in_production(self):
        for url in ["http://127.0.0.1:3425", "https://user:pass@example.com", "https://example.com/path", "https://example.com?key=x"]:
            with self.assertRaises(ValueError):
                upstream_url(url)
        self.assertEqual(upstream_url("https://example.com/"), "https://example.com")

    def test_zero_used_units_are_omitted_by_magpie(self):
        result = quota_cards({"data": [{"windows": [{"name": "New", "limit": 4600, "remaining": 100, "unit": "credits"}]}]})
        self.assertEqual(result[0]["windows"][0]["leftAmount"], 4600)


if __name__ == "__main__":
    unittest.main()
