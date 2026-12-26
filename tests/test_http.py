"""Le vrai serveur, sur un port libre, devant un faux Navidrome. Les droits sont vérifiés pour chaque
adresse de routes.py : une nouvelle adresse est testée sans rien ajouter ici."""
import hashlib
import http.client
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

from lyra import config, navidrome
from lyra.jobs import store, work
from lyra.server import app, auth, routes

PASSWORD = "motdepasse9"
# Une adresse ouverte à tous se décide : elle s'ajoute aussi ici
PUBLIC = {"GET /", "GET /index.html", "GET /manifest.webmanifest", "GET /icon.svg", "GET /icon-192.png",
          "GET /icon-512.png", "GET /partage", "GET /api/status", "GET /api/me", "POST /api/login",
          "POST /api/signup", "POST /api/logout", "POST /api/share"}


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


def where(route):
    return route.path + ("home" if route.path.endswith("/") and route.path != "/" else "")


def each(keep):
    return pytest.mark.parametrize("route", [r for r in routes.ROUTES if keep(r)],
                                   ids=lambda r: f"{r.method} {r.path}")


def test_ce_qui_est_ouvert_a_tous():
    assert {f"{r.method} {r.path}" for r in routes.ROUTES if not r.signed_in} == PUBLIC
    assert [r.path for r in routes.ROUTES if not r.form] == ["/api/share"]
    assert not [r for r in routes.ROUTES if r.admin and not r.signed_in]
    assert not [r for r in routes.ROUTES if r.path.startswith("/api/admin") and not r.admin]
    assert len({(r.method, r.path) for r in routes.ROUTES}) == len(routes.ROUTES)


@each(lambda r: r.signed_in)
def test_demande_une_connexion(ask, route):
    assert ask(route.method, where(route), None, X_Lyra="1")[0].status == 401
    r, _ = ask(route.method, where(route), None, X_Lyra="1", Cookie=f"{auth.COOKIE}=bGVh.9999999999.faux")
    assert r.status == 401


@each(lambda r: r.admin)
def test_reserve_aux_admins(ask, route):
    r, data = ask(route.method, where(route), "lea", {}, X_Lyra="1")
    assert r.status == 403 and "admin" in json.loads(data)["error"]


@each(lambda r: r.method == "POST" and r.form)
def test_refuse_un_formulaire_d_un_autre_site(ask, route):
    for user in (None, "lea", "jo"):
        r, data = ask("POST", where(route), user, {})
        assert r.status == 403 and json.loads(data) == {"error": "requête refusée"}


@each(lambda r: r.method == "GET")
def test_chaque_page_repond(ask, route):
    r, data = ask("GET", where(route), "jo")
    assert r.status == {"/partage": 303, "/api/preview": 404, "/api/admin/backup": 404}.get(route.path, 200), data
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_adresse_inconnue(ask):
    for method in ("GET", "POST"):
        assert ask(method, "/api/rien", None, X_Lyra="1")[0].status == 401
        assert ask(method, "/api/rien", "lea", X_Lyra="1")[0].status == 404
    assert ask("GET", "/api/send", "lea")[0].status == 404           # existe, mais en POST


def test_connexion_puis_deconnexion(ask):
    assert ask("POST", "/api/login", None, {"user": "lea", "pass": "faux"}, X_Lyra="1")[0].status == 401
    r, data = ask("POST", "/api/login", None, {"user": " Lea ", "pass": PASSWORD}, X_Lyra="1")
    assert r.status == 200 and json.loads(data) == {"user": "lea"}
    cookie, *flags = r.headers["Set-Cookie"].split("; ")
    assert {"HttpOnly", "SameSite=Lax", "Path=/"} <= set(flags) and "Secure" not in flags
    assert json.loads(ask("GET", "/api/me", Cookie=cookie)[1])["user"] == "lea"
    assert ask("GET", "/api/feed", Cookie=cookie)[0].status == 200
    r, _ = ask("POST", "/api/logout", None, X_Lyra="1", Cookie=cookie)
    assert r.headers["Set-Cookie"].startswith(f"{auth.COOKIE}=;") and "Max-Age=0" in r.headers["Set-Cookie"]
    r, _ = ask("POST", "/api/login", None, {"user": "lea", "pass": PASSWORD}, X_Lyra="1", X_Forwarded_Proto="https")
    assert "; Secure" in r.headers["Set-Cookie"]


def test_trop_d_essais(ask):
    for _ in range(8):
        ask("POST", "/api/login", None, {"user": "lea", "pass": "faux"}, X_Lyra="1")
    assert ask("POST", "/api/login", None, {"user": "lea", "pass": PASSWORD}, X_Lyra="1")[0].status == 429


def test_raccourci_avec_sa_cle(ask):
    key = json.loads(ask("POST", "/api/key", "lea", {}, X_Lyra="1")[1])["key"]
    assert ask("POST", "/api/share", None, {"text": "Zaz - Je veux"}, X_Lyra_Key="faux")[0].status == 401
    r, _ = ask("POST", "/api/share", None, {"text": "Zaz - Je veux"}, X_Lyra_Key=key, Content_Type="application/json")
    assert r.status == 200 and store.FEED.items("lea")[-1]["text"].endswith("Zaz - Je veux")


def test_une_erreur_de_la_personne_est_un_400(ask):
    r, data = ask("POST", "/api/send", "lea", {"text": " "}, X_Lyra="1")
    assert r.status == 400 and json.loads(data)["error"].startswith("Écris un titre")
