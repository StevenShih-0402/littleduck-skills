# tests/ops-gateway/fake_cloudflare.py
# 測試用的假 Cloudflare API：在本機執行緒起 HTTP 伺服器，記錄請求並以記憶體保存 DNS 記錄；只認一個 zone 與一個 token。
import json
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ZONE_ID = "zone-123"


class FakeCloudflare:
    def __init__(self, zone: str, token: str):
        self.zone = zone
        self.token = token
        self.records: dict[str, dict] = {}
        self.requests: list[dict] = []
        self._next = 1
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_port}/client/v4"

    def start(self) -> "FakeCloudflare":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def add(self, **record) -> str:
        record_id = f"rec{self._next:03d}"
        self._next += 1
        self.records[record_id] = {"id": record_id, "proxied": False, "ttl": 1, **record}
        return record_id

    def _handler(self):
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _reply(self, status, result=None, errors=()):
                body = json.dumps({"success": status < 400, "errors": list(errors), "result": result}).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

            def _handle(self, method):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else None
                parsed = urllib.parse.urlparse(self.path)
                query = dict(urllib.parse.parse_qsl(parsed.query))
                fake.requests.append(
                    {
                        "method": method,
                        "path": parsed.path,
                        "query": query,
                        "body": body,
                        "auth": self.headers.get("Authorization"),
                    }
                )
                if self.headers.get("Authorization") != f"Bearer {fake.token}":
                    return self._reply(403, errors=[{"message": "Authentication error"}])
                parts = parsed.path.split("/client/v4", 1)[1].strip("/").split("/")
                if parts == ["zones"]:
                    found = [{"id": ZONE_ID, "name": fake.zone}] if query.get("name") == fake.zone else []
                    return self._reply(200, found)
                if parts[:3] != ["zones", ZONE_ID, "dns_records"]:
                    return self._reply(404, errors=[{"message": "not found"}])
                if method == "GET":
                    records = [
                        r
                        for r in fake.records.values()
                        if all(r.get(k) == v for k, v in query.items() if k in ("name", "type", "content"))
                    ]
                    return self._reply(200, records)
                if method == "POST":
                    record_id = fake.add(**body)
                    return self._reply(200, fake.records[record_id])
                if method == "DELETE" and len(parts) == 4:
                    if parts[3] not in fake.records:
                        return self._reply(404, errors=[{"message": "Record not found"}])
                    fake.records.pop(parts[3])
                    return self._reply(200, {"id": parts[3]})
                return self._reply(405, errors=[{"message": "method"}])

            def do_GET(self):
                self._handle("GET")

            def do_POST(self):
                self._handle("POST")

            def do_DELETE(self):
                self._handle("DELETE")

        return Handler
