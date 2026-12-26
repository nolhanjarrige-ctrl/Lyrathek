"""Ce que le serveur fait d'une demande abîmée, malveillante, lente ou coupée."""
import http.client
import json
import socket
import struct
import threading
import time
from http.server import ThreadingHTTPServer

import pytest

from lyra import config, setup
from lyra.jobs import store
from lyra.server import app, auth
from serveur import PASSWORD, Navidrome


# --- Demandes abîmées ou malveillantes ------------------------------------------
@pytest.fixture
def raw(ask, ports):
    """raw(octets) -> la connexion, une fois ces octets envoyés tels quels"""
    opened = []

    def send(data):
        s = socket.create_connection(("127.0.0.1", ports[1]), timeout=10)
        opened.append(s)
        s.sendall(data)
        return s
    yield send
    for s in opened:
        s.close()


def answer(s):
    data = b""
    while part := s.recv(65536):
        data += part
    return data


def post(path, size, *headers):
    lines = [f"POST {path} HTTP/1.1", "Host: x", "X-Lyra: 1", f"Content-Length: {size}", *headers]
    return "\r\n".join([*lines, "", ""]).encode()


def signed_in(user):
    return f"Cookie: {auth.COOKIE}={auth.make_cookie(user)}"


def test_les_essais_en_attente_comptent_aussi(raw):
    """Cent demandes ouvertes d'abord, leurs mots de passe envoyés ensuite tous ensemble."""
    body = json.dumps({"user": "lea", "pass": "faux"}).encode()
    waiting = [raw(post("/api/login", len(body))) for _ in range(30)]
    for s in waiting:
        s.sendall(body)
    codes = [answer(s).split()[1] for s in waiting]
    assert codes.count(b"401") == auth.TRIES and codes.count(b"429") == 30 - auth.TRIES


def test_seuls_les_essais_rates_comptent(ask, monkeypatch):
    for _ in range(auth.TRIES + 2):
        assert ask("POST", "/api/login", None, {"user": "lea", "pass": PASSWORD}, X_Lyra="1")[0].status == 200
    monkeypatch.setattr(config, "NAVIDROME_URL", "http://127.0.0.1:9")
    assert ask("POST", "/api/login", None, {"user": "lea", "pass": PASSWORD}, X_Lyra="1")[0].status == 502
    assert not auth._FAILS


@pytest.mark.parametrize("size", ["-1", "abc", "1e3", "9" * 30])
@pytest.mark.parametrize("path", ["/api/login", "/auth/login", "/api/share", "/api/listen", "/api/upload?name=a.mp3",
                                  "/api/admin/restore"])
def test_taille_annoncee_fausse(raw, path, size):
    """Refusée tout de suite : -1 ferait lire jusqu'à remplir la mémoire."""
    store.KEYS.data["jo"] = "cle"
    assert answer(raw(post(path, size, signed_in("jo"), "X-Lyra-Key: cle"))).split()[1] == b"400"


def test_taille_annoncee_fausse_dans_l_assistant():
    server = ThreadingHTTPServer(("127.0.0.1", 0), setup.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        for data, code in ((post("/api/setup/state", "-1"), b"400"), (b"n'importe quoi\r\n\r\n", b"400"),
                           (b"GET http://[ HTTP/1.1\r\n\r\n", b"400"), (b"GET / HTTP/1.1\r\n\r\n", b"200")):
            with socket.create_connection(server.server_address, timeout=10) as s:
                s.sendall(data)
                assert code in answer(s)[:400]
    finally:
        server.shutdown()
        server.server_close()


def test_demande_illisible_a_une_reponse(raw, capfd):
    assert b"400" in answer(raw(b"\x16\x03\x01\x1b[2J bonjour tout le monde\r\n\r\n"))
    assert b" 400 " in answer(raw(b"GET http://[ HTTP/1.1\r\nHost: x\r\n\r\n"))[:40]
    store.KEYS.data["lea"] = "cle"
    assert b" 401 " in answer(raw(post("/api/share", 0, "X-Lyra-Key: cl\u00e9")))[:40]
    out, err = capfd.readouterr()
    assert "Traceback" not in out + err and "\x1b" not in out


@pytest.mark.parametrize("path,body", [
    ("/api/prefs", []), ("/api/prefs", None), ("/api/send", {"text": 5}), ("/api/login", {"user": 5, "pass": 1}),
    ("/api/login", {"user": "lea", "pass": [1]}), ("/api/signup", {"code": 1, "user": [], "pass": {}}),
    ("/api/playlists/sync", {"id": [1]}), ("/api/undo", {"id": [1]}), ("/api/artists/cap", {"fid": [1]}),
    ("/api/correct", {"id": 1, "text": 2}), ("/api/artist", {"id": "carte", "mode": "album", "k": None}),
    ("/api/artist", {"id": "carte", "picks": 3}), ("/api/admin/invites/revoke", {"code": 5})])
def test_json_du_mauvais_type(raw, path, body):
    """Une réponse claire, jamais une erreur du serveur."""
    store.FEED.data["jo"] = [{"id": "carte", "ts": 1, "text": "", "buttons": [], "kind": "artist", "used": None,
                              "extra": {"tracks": [], "albums": [{"title": "x"}]}}]
    data = json.dumps(body).encode()
    s = raw(post(path, len(data), signed_in("jo")) + data)
    assert int(answer(s).split()[1]) in (200, 400, 403, 404, 409)


# --- Connexions lentes ou coupées -------------------------------------------------
def left():
    return [p.name for p in config.TMP_DIR.iterdir()]


def soon(test):
    end = time.time() + 5
    while not test() and time.time() < end:
        time.sleep(0.02)
    assert test()


def test_envoi_coupe_sans_reste(raw, monkeypatch, capfd):
    head = post("/api/upload?name=a.mp3", 10**6, signed_in("lea"))
    s = raw(head + b"x" * 5000)
    soon(left)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))   # coupure nette
    s.close()
    soon(lambda: not left())
    monkeypatch.setattr(app.Handler, "timeout", 0.3)
    got = answer(raw(head + b"x" * 5000))                                        # réseau perdu, sans coupure
    assert got.split()[1] == b"400" and not left() and not store.FEED.items("lea")
    assert "Traceback" not in "".join(capfd.readouterr())


def test_connexion_muette_abandonnee(raw, monkeypatch):
    monkeypatch.setattr(app.Handler, "timeout", 0.3)
    assert answer(raw(b"")) == b"" and answer(raw(b"GET / HT")) == b""


def test_lecteur_en_pause_pas_coupe(raw, monkeypatch):
    """Le navigateur ne lit plus rien pendant la pause, puis prend la suite."""
    big = b"s" * 30_000_000                                          # plus que les tampons du système
    monkeypatch.setattr(app.Handler, "timeout", 0.3)

    def song(self):
        self.send_response(200)
        self.send_header("Content-Type", "audio/mpeg")
        self.end_headers()
        self.wfile.write(big)
    monkeypatch.setattr(Navidrome, "do_GET", song)
    s = raw(f"GET /api/music/stream?id=1 HTTP/1.1\r\nHost: x\r\n{signed_in('lea')}\r\n\r\n".encode())
    time.sleep(1)
    assert len(answer(s).partition(b"\r\n\r\n")[2]) == len(big)


# --- Adresse du visiteur derrière un proxy ----------------------------------------
@pytest.mark.parametrize("cloudflare,headers,want", [
    (False, {}, "::ffff:127.0.0.1"),
    (False, {"X-Forwarded-For": "203.0.113.7"}, "203.0.113.7"),
    (False, {"X-Forwarded-For": "1.1.1.1, 203.0.113.7"}, "203.0.113.7"),                 # la première est inventée
    (False, {"X-Forwarded-For": "1.1.1.1, 203.0.113.7, 10.0.0.2"}, "203.0.113.7"),       # deux relais à nous
    (False, {"X-Forwarded-For": "10.0.0.9, 10.0.0.2"}, "10.0.0.2"),                      # quelqu'un du réseau local
    (False, {"X-Forwarded-For": "203.0.113.7", "CF-Connecting-IP": "1.1.1.1"}, "203.0.113.7"),
    (True, {"X-Forwarded-For": "198.51.100.1", "CF-Connecting-IP": "203.0.113.7"}, "203.0.113.7"),
    (True, {"X-Forwarded-For": "203.0.113.7"}, "203.0.113.7")])
def test_adresse_du_visiteur(monkeypatch, cloudflare, headers, want):
    monkeypatch.setenv("LYRA_TRUSTED_PROXIES", "127.0.0.1,10.0.0.0/8")
    monkeypatch.setattr(config, "TRUSTED_PROXIES", config._networks("LYRA_TRUSTED_PROXIES"))
    monkeypatch.setattr(config, "CLOUDFLARE", cloudflare)
    site = app.Handler.__new__(app.Handler)
    site.headers = http.client.HTTPMessage()
    for k, v in headers.items():
        site.headers[k] = v
    site.client_address = ("::ffff:127.0.0.1", 1)
    assert site.client_ip() == want
    site.client_address = ("198.51.100.9", 1)                                # pas un relais : rien à croire
    assert site.client_ip() == "198.51.100.9"


def test_adresse_sur_plusieurs_lignes(monkeypatch):
    monkeypatch.setenv("LYRA_TRUSTED_PROXIES", "127.0.0.1")
    monkeypatch.setattr(config, "TRUSTED_PROXIES", config._networks("LYRA_TRUSTED_PROXIES"))
    site = app.Handler.__new__(app.Handler)
    site.headers = http.client.HTTPMessage()
    site.headers["X-Forwarded-For"] = "1.1.1.1"                              # du visiteur
    site.headers["X-Forwarded-For"] = "203.0.113.7"                          # ajoutée par le relais
    site.client_address = ("127.0.0.1", 1)
    assert site.client_ip() == "203.0.113.7"
