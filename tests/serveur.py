"""Le vrai serveur du site devant un faux Navidrome : les fixtures `ports` et `ask` (voir conftest.py)."""
import hashlib
import http.client
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

from lyra import config, navidrome
from lyra.jobs import store, work
from lyra.server import app, auth

PASSWORD = "motdepasse9"


class Navidrome(BaseHTTPRequestHandler):
    """Un Navidrome vide, où tout le monde a le même mot de passe."""
    def log_message(self, *a):
        pass

    def do_GET(self):
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        ok = "t" not in q or q["t"] in (hashlib.md5((PASSWORD + q["s"]).encode()).hexdigest(), "jeton")
        body = {"subsonic-response": {"status": "ok"} if ok else {"status": "failed", "error": {"code": 40}}}
        if url.path.startswith("/api/"):
            body = []
        self.reply(body)

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.reply({"token": "t", "isAdmin": True})

    def reply(self, body):
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture(scope="module")
def ports():
    servers = [ThreadingHTTPServer(("127.0.0.1", 0), h) for h in (Navidrome, app.Handler)]
    for s in servers:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    yield [s.server_port for s in servers]
    for s in servers:
        s.shutdown()
        s.server_close()


@pytest.fixture
def ask(ports, monkeypatch):
    """ask(méthode, adresse, compte ou None, corps, en-têtes) -> (réponse, contenu)"""
    monkeypatch.setattr(config, "NAVIDROME_URL", f"http://127.0.0.1:{ports[0]}")
    monkeypatch.setattr(config, "ADMINS", {"jo"})
    monkeypatch.setitem(navidrome._ADMIN, "t", None)
    monkeypatch.setattr(work, "WORK", work.Work())           # personne n'y travaille
    for user in ("lea", "jo"):
        store.TOKENS.data[user] = {"t": "jeton", "s": "sel"}

    def send(method, path, user=None, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", ports[1], timeout=10)
        if user:
            headers["Cookie"] = f"{auth.COOKIE}={auth.make_cookie(user)}"
        headers = {k.replace("_", "-"): v for k, v in headers.items()}
        c.request(method, path, None if body is None else json.dumps(body), headers)
        r = c.getresponse()
        return r, r.read()
    yield send
    auth._FAILS.clear()
    for box in (store.TOKENS, store.FEED, store.KEYS, store.PREFS, store.GONE):
        box.data.clear()
