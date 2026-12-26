import contextlib
import http.client
import json
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

from lyra import config, updates
from lyra.jobs import store
from lyra.server import app, auth, player_views

SOUND = bytes(range(256)) * 40


class Navidrome(BaseHTTPRequestHandler):
    """Juste ce que le lecteur demande."""
    calls = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        what = url.path.rsplit("/", 1)[1]
        self.calls.append((what, q))
        if what == "stream" and q["id"] == "s1":
            code, body, head = 200, SOUND, {"Content-Type": "audio/mpeg", "Accept-Ranges": "bytes"}
            if rng := self.headers.get("Range"):
                a = int(rng[6:].split("-")[0])
                code, body = 206, SOUND[a:]
                head["Content-Range"] = f"bytes {a}-{len(SOUND) - 1}/{len(SOUND)}"
        else:
            song = {"id": "s1", "title": "Je veux", "artist": "Zaz", "duration": 200, "starred": "2026-01-01"}
            res = {"getAlbum": {"album": {"id": "a1", "name": "Zaz", "song": [song]}},
                   "scrobble": {}, "star": {}}.get(what)
            ans = {"status": "ok", **res} if res is not None else {"status": "failed", "error": {"code": 70}}
            code, body = 200, json.dumps({"subsonic-response": ans}).encode()
            head = {"Content-Type": "application/json"}
        self.send_response(code)
        for k, v in {**head, "Content-Length": str(len(body))}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def ask(monkeypatch):
    servers = [ThreadingHTTPServer(("127.0.0.1", 0), h) for h in (Navidrome, app.Handler)]
    for s in servers:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setattr(config, "NAVIDROME_URL", f"http://127.0.0.1:{servers[0].server_port}")
    monkeypatch.setattr(config, "ADMINS", {"jo"})
    Navidrome.calls.clear()
    store.TOKENS.data["lea"] = {"t": "jeton", "s": "sel"}

    def send(path, body=None, user="lea", **headers):
        c = http.client.HTTPConnection("127.0.0.1", servers[1].server_port, timeout=10)
        if user:
            headers["Cookie"] = f"{auth.COOKIE}={auth.make_cookie(user)}"
        if body is not None:
            headers["X-Lyra"] = "1"
        c.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body), headers)
        r = c.getresponse()
        return r, r.read()
    yield send
    store.TOKENS.data.clear()
    for s in servers:
        s.shutdown()
        s.server_close()


def test_le_son_passe_par_le_site(ask):
    r, data = ask("/api/music/stream?id=s1")
    assert r.status == 200 and data == SOUND and r.headers["Content-Type"] == "audio/mpeg"
    r, data = ask("/api/music/stream?id=s1", Range="bytes=100-")
    assert r.status == 206 and data == SOUND[100:] and r.headers["Content-Range"].startswith("bytes 100-")
    assert {q["u"] for _, q in Navidrome.calls} == {"lea"}           # au nom du compte, jamais de l'admin


def test_le_lecteur_demande_une_connexion(ask):
    assert ask("/api/music/stream?id=s1", user=None)[0].status == 401
    r, data = ask("/api/music/home", user="tom")                      # connecté, mais sans jeton Navidrome
    assert r.status == 409 and json.loads(data)["relogin"]
    assert not Navidrome.calls


def test_vues_et_erreurs(ask):
    r, data = ask("/api/music/album?id=a1")
    assert r.status == 200
    assert json.loads(data)["songs"][0] == {
        "id": "s1", "title": "Je veux", "artist": "Zaz", "artistId": None, "album": "", "albumId": None,
        "duration": 200, "cover": None, "star": True}
    assert ask("/api/music/album")[0].status == 400
    assert ask("/api/music/stream?id=absent")[0].status == 502        # Navidrome répond une erreur en JSON
    assert ask("/api/music/ping")[0].status == 404


def test_favori_et_ecoute(ask):
    assert ask("/api/music/star", {"id": "s1", "on": True})[0].status == 200
    ask("/api/music/heard", {"id": "s1", "on": True})
    assert [(w, q.get("submission")) for w, q in Navidrome.calls] == [("star", None), ("scrobble", "true")]


def test_mises_a_jour(ask, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "lyra.env")
    monkeypatch.setattr(updates, "REQUEST", tmp_path / "update-request")
    monkeypatch.setattr(config, "AUTO_UPDATE", False)
    path = "/api/admin/updates"
    assert ask(path, {"on": True})[0].status == 403                   # réservé aux admins
    assert ask(path, {"on": True}, user="jo")[0].status == 409        # aucun programme de mise à jour
    state = tmp_path / "update.json"
    state.write_text("null\n")
    monkeypatch.setattr(config, "UPDATER", state)
    r, data = ask(path, {"on": True}, user="jo")
    assert json.loads(data)["on"] and 'LYRA_AUTO_UPDATE="1"' in config.CONFIG_FILE.read_text()
    ask(path, {"on": False}, user="jo")
    assert 'LYRA_AUTO_UPDATE="0"' in config.CONFIG_FILE.read_text() and not updates.REQUEST.exists()
    r, data = ask(path + "/now", {}, user="jo")
    assert json.loads(data)["asked"] and updates.REQUEST.exists()


def test_quelle_version_est_plus_recente(monkeypatch):
    monkeypatch.setattr(updates, "__version__", "0.9.1")
    assert updates.newer("0.10.0") and not updates.newer("0.9.1") and not updates.newer("0.9.0")


def test_version_pas_encore_prete(ask, monkeypatch):
    def answer(code):
        def urlopen(url, timeout):
            if code == 200:
                return contextlib.nullcontext()
            raise urllib.error.HTTPError(url, code, "", {}, None)
        monkeypatch.setattr(updates.urllib.request, "urlopen", urlopen)
        r, data = ask("/api/admin/updates/check", {}, user="jo")
        return r.status, json.loads(data).get("ready")
    monkeypatch.setattr(updates, "latest", lambda: "99.0")
    assert [answer(c) for c in (200, 404, 500)] == [(200, True), (200, False), (502, None)]
    monkeypatch.setattr(updates, "latest", lambda: "0.0.1")
    assert answer(500) == (200, False)


def test_accueil_les_artistes_ecoutes_d_abord():
    def call(endpoint, **q):
        album = {"id": "b1", "name": "B", "artistId": "b", "coverArt": "al-b1"}
        return {"getPlaylists": {}, "getAlbumList2": {"albumList2": {"album": [album] if q.get("type") == "frequent" else []}},
                "getArtists": {"artists": {"index": [{"artist": [{"id": "a", "name": "A", "albumCount": 1},
                    {"id": "b", "name": "B", "albumCount": 1}, {"id": "c", "name": "C", "albumCount": 9}]}]}}}[endpoint]
    got = player_views.home(call, {})
    assert [a["id"] for a in got["artists"]] == ["b", "c", "a"] and got["playlists"] == []
    assert [a["cover"] for a in got["artists"]] == ["al-b1", None, None]
