# tests/ops-gateway/fake_jenkins.py
# 測試用的假 Jenkins：在本機執行緒起 HTTP 伺服器，依 (method, path) 回傳預先設定的回應並記錄請求；只認一組 Basic 帳號與 token。
import base64
import json
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeJenkins:
    def __init__(self, user: str, token: str):
        self.auth = "Basic " + base64.b64encode(f"{user}:{token}".encode()).decode()
        self.routes: dict[tuple[str, str], tuple[int, bytes, dict]] = {}
        self.requests: list[dict] = []
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_port}"

    def start(self) -> "FakeJenkins":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def respond(self, method: str, path: str, body=None, status: int = 200, headers: dict | None = None) -> None:
        data = body.encode() if isinstance(body, str) else json.dumps(body).encode() if body is not None else b""
        self.routes[(method, path)] = (status, data, headers or {})

    def _handler(self):
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _handle(self, method):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length).decode() if length else ""
                parsed = urllib.parse.urlparse(self.path)
                fake.requests.append(
                    {
                        "method": method,
                        "path": parsed.path,
                        "query": parsed.query,
                        "body": body,
                        "auth": self.headers.get("Authorization"),
                    }
                )
                if self.headers.get("Authorization") != fake.auth:
                    status, data, headers = 401, b"Unauthorized", {}
                else:
                    status, data, headers = fake.routes.get((method, parsed.path), (404, b"Not Found", {}))
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                self._handle("GET")

            def do_POST(self):
                self._handle("POST")

        return Handler
