"""Un petit Navidrome de théâtre : deux comptes, trois albums, un même son pour tous les morceaux.

Il ne répond qu'à ce que le site demande pendant les tests du navigateur.
"""
import hashlib
import io
import json
import math
import re
import struct
import threading
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ACCOUNTS = {"ana": "motdepasse-ana", "bob": "motdepasse-bob"}        # ana est administratrice
ALBUMS = {"al1": ("Matin", "Les Tests", 9), "al2": ("Midi", "Les Tests", 3), "al3": ("Soir", "Nina Essai", 4)}
ARTISTS = {"Les Tests": "ar1", "Nina Essai": "ar2"}
SONGS = [{"id": f"{al}-{n}", "title": f"{name} {n}", "artist": artist, "artistId": ARTISTS[artist], "album": name,
          "albumId": al, "duration": 20}
         for al, (name, artist, count) in ALBUMS.items() for n in range(1, count + 1)]
STARS = {name: set() for name in ACCOUNTS}


def sound(seconds=20, rate=8000):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setparams((1, 2, rate, 0, "NONE", ""))
        w.writeframes(b"".join(struct.pack("<h", int(3000 * math.sin(k / 6))) for k in range(seconds * rate)))
    return out.getvalue()


SOUND = sound()


def album(key):
    name, artist, count = ALBUMS[key]
    return {"id": key, "name": name, "artist": artist, "artistId": ARTISTS[artist], "year": 2020, "songCount": count}


def artist(name):
    return {"id": ARTISTS[name], "name": name, "albumCount": sum(a[1] == name for a in ALBUMS.values())}


def answer(call, user, q):
    """Le contenu de « subsonic-response » pour un appel."""
    songs = [{**s, **({"starred": "2026-01-01"} if s["id"] in STARS[user] else {})} for s in SONGS]
    key, text = q.get("id", ""), q.get("query", "").lower()
    if call in ("star", "unstar"):
        (STARS[user].add if call == "star" else STARS[user].discard)(key)
    return {
        "getPlaylists": lambda: {"playlists": {"playlist": [
            {"id": f"pl-{user}", "name": f"Liste de {user}", "songCount": 1, "owner": user}]}},
        "getPlaylist": lambda: {"playlist": {"id": key, "name": f"Liste de {user}", "entry": songs[:1]}},
        "getAlbumList2": lambda: {"albumList2": {"album": [album(k) for k in ALBUMS] if q.get("offset", "0") == "0" else []}},
        "getArtists": lambda: {"artists": {"index": [{"name": "A", "artist": [artist(n) for n in ARTISTS]}]}},
        "getAlbum": lambda: {"album": {**album(key), "song": [s for s in songs if s["albumId"] == key]}},
        "getArtist": lambda: {"artist": next({**artist(n), "album": [album(k) for k, a in ALBUMS.items() if a[1] == n]}
                                             for n, i in ARTISTS.items() if i == key)},
        "getStarred2": lambda: {"starred2": {"song": [s for s in songs if "starred" in s]}},
        "getRandomSongs": lambda: {"randomSongs": {"song": songs}},
        "getSong": lambda: {"song": next(s for s in songs if s["id"] == key)},
        "search3": lambda: {"searchResult3": {"song": [s for s in songs if text in s["title"].lower()]}},
        "getScanStatus": lambda: {"scanStatus": {"scanning": False}},
    }.get(call, dict)()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def reply(self, body, code=200, ctype="application/json", **headers):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        for k, v in {"Content-Type": ctype, "Content-Length": len(data), **headers}.items():
            self.send_header(k.replace("_", "-"), str(v))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if self.path != "/auth/login":
            return self.reply({})
        name = b.get("username")
        if ACCOUNTS.get(name) != b.get("password"):
            return self.reply({"error": "non"}, 401)
        return self.reply({"token": "t", "id": name, "username": name, "isAdmin": name == "ana",
                           "subsonicSalt": "s", "subsonicToken": "t"})

    def do_GET(self):
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/ping":
            return self.reply(b".", ctype="text/plain")
        if url.path == "/app/":
            return self.reply(b'{"firstTime": false}', ctype="text/html")
        if url.path == "/api/user":
            return self.reply([{"id": n, "userName": n, "isAdmin": n == "ana"} for n in ACCOUNTS])
        if not url.path.startswith("/rest/"):
            return self.reply([])
        call, user = url.path.removeprefix("/rest/").removesuffix(".view"), q.get("u", "").lower()
        if hashlib.md5((ACCOUNTS.get(user, "?") + q.get("s", "")).encode()).hexdigest() != q.get("t"):
            return self.reply({"subsonic-response": {"status": "failed", "error": {"code": 40, "message": "non"}}})
        if call == "stream":
            m = re.match(r"bytes=(\d+)-(\d*)$", self.headers.get("Range") or "")
            if not m:
                return self.reply(SOUND, ctype="audio/wav", Accept_Ranges="bytes")
            a, z = int(m[1]), min(int(m[2] or len(SOUND) - 1), len(SOUND) - 1)
            return self.reply(SOUND[a:z + 1], 206, "audio/wav", Accept_Ranges="bytes",
                              Content_Range=f"bytes {a}-{z}/{len(SOUND)}")
        return self.reply({"subsonic-response": {"status": "ok", "version": "1.16.1", **answer(call, user, q)}})


def start():
    """(serveur, adresse) ; il s'arrête avec server.shutdown()."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}"
