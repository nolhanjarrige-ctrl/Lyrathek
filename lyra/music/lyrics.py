"""Paroles synchronisées, lues sur LRCLIB (gratuit, sans clé).

Rien n'est inventé : un morceau instrumental ou introuvable reste sans paroles.
"""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from mutagen import File as MutagenFile

from .. import __version__

UA = f"Lyrathek/{__version__} (self-hosted music library)"
BASE = "https://lrclib.net/api"


def read_meta(path):
    try:
        a = MutagenFile(str(path), easy=True)
        tags = a.tags if a else None
        g = lambda k: ((tags.get(k) or [""])[0] if tags else "")
        dur = int(a.info.length) if (a and a.info and a.info.length) else 0
        return g("artist").strip(), g("title").strip(), g("album").strip(), dur
    except Exception:
        return "", "", "", 0


def _get(url, tries=3):
    """GET JSON avec retry/backoff. Renvoie (json|None, '404'|'ok'|'err')."""
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode("utf-8")), "ok"
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None, "404"
            if e.code == 429:                     # trop de requêtes -> on patiente
                time.sleep(3 * (attempt + 1))
                continue
            return None, "err"
        except Exception:
            time.sleep(2 * (attempt + 1))
    return None, "err"


def fetch_synced(artist, title, album, dur):
    """Renvoie (contenu_lrc, 'synced') ou (None, raison)."""
    q = urllib.parse.urlencode({
        "artist_name": artist, "track_name": title,
        "album_name": album, "duration": dur or 0})
    d, st = _get(f"{BASE}/get?{q}")
    if st == "err":
        return None, "erreur"
    if d:
        if d.get("instrumental"):
            return None, "instrumental"
        if d.get("syncedLyrics"):
            return d["syncedLyrics"], "synced"
    # recherche large (duration souvent légèrement différente)
    if artist or title:
        q = urllib.parse.urlencode({"track_name": title, "artist_name": artist})
        res, st = _get(f"{BASE}/search?{q}")
        if st == "err":
            return None, "erreur"
        if isinstance(res, list):
            # même morceau = durée proche (± 3 s) : jamais les paroles d'un autre titre
            if dur:
                res = [r for r in res if abs((r.get("duration") or 0) - dur) <= 3]
            for r in res:
                if r.get("syncedLyrics"):
                    return r["syncedLyrics"], "synced"
    return None, "rien"
