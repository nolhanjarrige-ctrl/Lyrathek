"""Un morceau Deezer, lu sur l'API publique de Deezer (sans clé) : son audio, lui, est protégé."""
import json
import re

from ..i18n import tr
from . import webpage

TRACK_RE = re.compile(r"deezer\.com/(?:[a-z]{2}(?:-[a-z]{2})?/)?track/(\d+)", re.I)


def track(tid, get=webpage.get):
    """{"artist", "title", "album", "cover"} ; lève une exception lisible sinon."""
    d = json.loads(get(f"https://api.deezer.com/track/{tid}", timeout=15))
    if d.get("error") or not d.get("title"):
        raise RuntimeError(tr("introuvable / indisponible"))
    album = d.get("album") or {}
    return {"artist": (d.get("artist") or {}).get("name") or "", "title": d["title"],
            "album": album.get("title"), "cover": album.get("cover_xl")}
