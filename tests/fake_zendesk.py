"""
A small local stand-in for the parts of the Zendesk API that the app uses.
Its tickets are NOT real. It is for the automated tests, and for trying the
Integrations page without a Zendesk account:

    python tests/fake_zendesk.py

Then put this in .streamlit/secrets.toml:

    [zendesk]
    test_url = "http://127.0.0.1:9123"
    client_id = "test-client"
    client_secret = "test-secret"
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

CLIENT_ID, CLIENT_SECRET = "test-client", "test-secret"


class FakeZendesk(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port=0):
        super().__init__(("127.0.0.1", port), Handler)
        self.lock = threading.Lock()
        self.tokens = set()
        self.tickets = []
        self.keys = {}        # idempotency key -> (request body, ticket)
        self.requests = []    # (method, path)
        self.failures = []    # planned answers: (method, code, headers) or (method, "lost")

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_port}"

    def expire_tokens(self):
        self.tokens.clear()

    def expire_keys(self):   # Zendesk forgets keys after two hours
        self.keys.clear()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def answer(self, code, body, headers=None):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def handle_call(self):
        fake, url = self.server, urlsplit(self.path)
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        with fake.lock:
            fake.requests.append((self.command, url.path))
            if url.path == "/oauth/tokens":
                form = {name: values[0] for name, values in parse_qs(raw).items()}
                if (form.get("client_id"), form.get("client_secret"), form.get("grant_type")) != (
                        CLIENT_ID, CLIENT_SECRET, "client_credentials"):
                    return self.answer(401, {"error": "invalid_client"})
                token = f"token-{len(fake.requests)}"
                fake.tokens.add(token)
                return self.answer(200, {"access_token": token, "token_type": "bearer",
                                         "scope": form.get("scope"), "expires_in": 1800})

            if self.headers.get("Authorization", "").removeprefix("Bearer ") not in fake.tokens:
                return self.answer(401, {"error": "invalid_token"})
            planned = fake.failures.pop(0) if fake.failures and fake.failures[0][0] == self.command else None
            if planned and planned[1] != "lost":
                return self.answer(planned[1], {"error": "Planned", "description": "Planned failure"}, planned[2])

            code, body = self.api(url, raw)
            if planned:   # the work was done, but the answer never arrives
                self.close_connection = True
                return None
            return self.answer(code, body)

    def api(self, url, raw):
        fake = self.server
        if self.command == "GET" and url.path == "/api/v2/tickets.json":
            wanted = parse_qs(url.query).get("external_id")
            return 200, {"tickets": [t for t in fake.tickets if not wanted or t["external_id"] == wanted[0]]}
        if self.command == "POST" and url.path == "/api/v2/tickets.json":
            key = self.headers.get("Idempotency-Key")
            if key in fake.keys:
                sent, ticket = fake.keys[key]
                if sent != raw:
                    return 400, {"error": "IdempotentRequestError",
                                 "description": "Request parameters don't match the given idempotency key"}
                return 201, {"ticket": ticket}
            ticket = {**json.loads(raw)["ticket"], "id": len(fake.tickets) + 1, "notes": []}
            fake.tickets.append(ticket)
            fake.keys[key] = (raw, ticket)
            return 201, {"ticket": ticket}
        if self.command == "PUT":
            number = int(url.path.rsplit("/", 1)[1].removesuffix(".json"))
            for ticket in fake.tickets:
                if ticket["id"] == number:
                    ticket["notes"].append(json.loads(raw)["ticket"]["comment"])
                    return 200, {"ticket": ticket}
        return 404, {"error": "RecordNotFound", "description": "Not found"}

    do_GET = do_POST = do_PUT = handle_call


if __name__ == "__main__":
    server = FakeZendesk(9123)
    print(f"Local stand-in for Zendesk on {server.url}. Its tickets are not real. Ctrl+C stops it.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
