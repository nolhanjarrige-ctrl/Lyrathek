"""Titres d'un lien Spotify, lus sur sa page publique."""
import json
import re
import urllib.request

from ..i18n import tr
from . import webpage

SPOTIFY_RE = re.compile(r"(?:open\.spotify\.com/|spotify:)(?:intl-[A-Za-z-]+/|embed/)?"
                        r"(track|album|playlist)[/:]([A-Za-z0-9]+)")


def _spotify_embed(kind, sid):
    url = f"https://open.spotify.com/embed/{kind}/{sid}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=25) as r:
        html = r.read().decode("utf-8", "replace")
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        raise RuntimeError(tr("page Spotify illisible (format changé ?)"))
    return json.loads(m.group(1))


def resolve(kind, sid):
    data = _spotify_embed(kind, sid)
    entity = webpage.find_key(data, "entity") or {}
    name = entity.get("title") or entity.get("name") or "?"
    label = {"track": f"« {name} »", "album": tr("Album « {name} »", name=name),
             "playlist": f"Playlist « {name} »"}.get(kind, f"« {name} »")
    tracks = []
    tl = webpage.find_key(data, "trackList")
    if tl:
        for t in tl:
            if not isinstance(t, dict):
                continue
            title = (t.get("title") or "").strip()
            artist = (t.get("subtitle") or "").strip()
            if title:
                tracks.append((artist, title))
    else:
        title = (entity.get("title") or "").strip()
        artist = (entity.get("subtitle") or "").strip()
        if title:
            tracks.append((artist, title))
    return label, tracks
