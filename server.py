"""Read-only quota portal. Python 3.10+, standard library only."""
import datetime
import http.server
import json
import math
import os
import pathlib
import re
import threading
import urllib.error
import urllib.parse
import urllib.request

VERSION = "0.1.0"
WEB = pathlib.Path(__file__).resolve().parent / "web"
POLICY = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'"


class PortalError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # Never forward a gateway key to a redirected origin.


def upstream_url(value, allow_http=False):
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != "https" and not (allow_http and parsed.scheme == "http")) or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in ("", "/"):
        raise ValueError("PORTAL_GATEWAY_URL must be an HTTPS origin, without a path or credentials")
    return value.rstrip("/")


def clean_text(value, limit=300):
    return str(value)[:limit] if isinstance(value, (str, int, float)) else ""


def number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def quota_cards(data):
    if not isinstance(data, dict) or not isinstance(data.get("data"), list):
        raise PortalError(502, "网关返回的额度数据格式不正确。")
    cards = []
    for account in data["data"][:300]:
        if not isinstance(account, dict):
            continue
        card = {key: clean_text(account.get(key)) for key in ("provider", "name", "plan", "alias", "readAt")}
        card["windows"] = []
        for window in (account.get("windows") or [])[:30]:
            if not isinstance(window, dict):
                continue
            item = {key: clean_text(window.get(key)) for key in ("name", "display", "unit", "resetsAt", "runsOutAt")}
            for key in ("used", "remaining", "amount", "limit", "runsOut"):
                if number(window.get(key)) is not None:
                    item[key] = window[key]
            # Amount is used units, while remaining is a percentage.
            if "limit" in item:
                item["leftAmount"] = max(0, item["limit"] - item.get("amount", 0))
            card["windows"].append(item)
        if account.get("error") or account.get("unavailable"):
            card["unavailable"] = True
        cards.append(card)
    return cards


class Gateway:
    def __init__(self, base):
        self.base = base
        # Ignore environment proxy settings and never accept redirects.
        self.client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def read(self, path, key):
        request = urllib.request.Request(self.base + path, headers={"Authorization": "Bearer " + key, "Accept": "application/json", "User-Agent": "magpie-quota-portal/" + VERSION})
        try:
            with self.client.open(request, timeout=18) as response:
                raw = response.read(2 * 1024 * 1024 + 1)
                if len(raw) > 2 * 1024 * 1024:
                    raise PortalError(502, "网关返回的数据过大。")
                return json.loads(raw)
        except urllib.error.HTTPError as error:
            error.close()
            if error.code == 401:
                raise PortalError(401, "密钥无效、已停用或已过期，请检查后重试。") from None
            if error.code == 403:
                raise PortalError(403, "该密钥没有查看供应商额度的权限，请联系网关管理员。") from None
            if error.code == 429:
                raise PortalError(429, "查询过于频繁，请稍后重试。") from None
            raise PortalError(502, "网关暂时无法提供额度数据，请稍后重试。") from None
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            raise PortalError(502, "暂时无法连接额度接口，请稍后重试。") from None

    def query(self, key):
        limit = self.read("/v1/magpie/limit", key)
        # Some loopback gateways trust even an invalid key. Fail closed if
        # accidentally configured against that owner-level, unnamed identity.
        if not isinstance(limit, dict) or not isinstance(limit.get("key"), str) or not limit["key"].strip():
            raise PortalError(401, "未识别到具名网关密钥，请输入管理员分配的 API 密钥。")
        result = {"keyName": clean_text(limit["key"]), "limited": limit.get("limited") is True,
                  "limits": [], "accounts": [], "queriedAt": datetime.datetime.now(datetime.timezone.utc).isoformat()}
        for item in (limit.get("limits") or [])[:10]:
            if isinstance(item, dict):
                result["limits"].append({k: v for k, v in item.items() if k in ("period", "days", "hours", "reset", "tokens", "cost", "tokenLimit", "costLimit", "tokensLeft", "costLeft", "models", "resetUnknown")})
        try:
            result["accounts"] = quota_cards(self.read("/v1/magpie/quotas", key))
        except PortalError as error:
            if error.status != 403:
                raise
            result["quotaNotice"] = error.message
        return result


def handler_for(gateway, allowed_origins):
    slots = threading.BoundedSemaphore(6)

    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = "QuotaPortal"

        def log_message(self, *_args):
            pass  # No request, URL, Authorization, or upstream response logs.

        def reply(self, code, body, mime="application/json; charset=utf-8", cors=False):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", POLICY)
            if cors and self.headers.get("Origin") == "null":
                self.send_header("Access-Control-Allow-Origin", "null")
                self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Authorization")
                self.send_header("Vary", "Origin")
            self.end_headers()
            self.wfile.write(body)

        def origin_ok(self):
            origin = self.headers.get("Origin")
            return not origin or origin == "null" or origin in allowed_origins

        def do_OPTIONS(self):
            if urllib.parse.urlsplit(self.path).path != "/api/query" or not self.origin_ok():
                self.reply(403, {"error": "请求来源或路径不允许。"})
                return
            self.reply(204, b"", cors=True)

        def do_POST(self):
            self.reply(405, {"error": "此查询服务仅支持只读请求。"})

        def do_GET(self):
            path = urllib.parse.urlsplit(self.path).path
            if path == "/api/query":
                if not self.origin_ok():
                    self.reply(403, {"error": "请求来源不允许。"})
                    return
                authorization = self.headers.get("Authorization", "")
                match = re.fullmatch(r"Bearer ([!-~]{8,4096})", authorization)
                if not match or " " in match[1]:
                    self.reply(401, {"error": "请输入有效的网关 API 密钥。"}, cors=True)
                    return
                if not slots.acquire(blocking=False):
                    self.reply(503, {"error": "当前查询较多，请稍后重试。"}, cors=True)
                    return
                try:
                    self.reply(200, gateway.query(match[1]), cors=True)
                except PortalError as error:
                    self.reply(error.status, {"error": error.message}, cors=True)
                except Exception:
                    self.reply(502, {"error": "查询暂时失败，请稍后重试。"}, cors=True)
                finally:
                    slots.release()
                return
            if path == "/healthz":
                self.reply(200, {"ok": True, "version": VERSION})
                return
            assets = {"/": ("index.html", "text/html; charset=utf-8"), "/app.js": ("app.js", "text/javascript; charset=utf-8"), "/style.css": ("style.css", "text/css; charset=utf-8")}
            if path not in assets:
                self.reply(404, {"error": "页面不存在。"})
                return
            file, mime = assets[path]
            self.reply(200, (WEB / file).read_bytes(), mime)

    return Handler


def main():
    base = upstream_url(os.environ["PORTAL_GATEWAY_URL"])
    origins = set(filter(None, os.environ.get("PORTAL_ALLOWED_ORIGINS", base).split(",")))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("PORTAL_PORT", "3480"))), handler_for(Gateway(base), origins))
    server.daemon_threads = True
    server.serve_forever()


if __name__ == "__main__":
    main()
