"""Propositions pendant la frappe."""
import re
import threading
import time
from difflib import SequenceMatcher

from ..music import sources
from ..music.ytmusic import ytm
from . import artist_follow, artists


def _subs(txt):
    """« 8.7M subscribers » / « 8,7 M abonnés » -> 8700000 (0 si inconnu)."""
    m = re.search(r"([\d.,]+)\s*([KkMmBb]|k|M|Md|Mrd)?", str(txt or ""))
    if not m:
        return 0
    try:
        n = float(m.group(1).replace(",", "."))
    except ValueError:
        return 0
    mult = {"k": 1e3, "m": 1e6, "b": 1e9, "md": 1e9, "mrd": 1e9}.get((m.group(2) or "").lower(), 1)
    return int(n * mult)


_SUGG = {}
_SUGG_LOCK = threading.Lock()


def suggest(user, q):
    q = re.sub(r"\s+", " ", q or "").strip()[:80]
    if len(q) < 2 or sources.URL_RE.search(q) or ytm() is None:
        return {"q": q, "words": [], "items": []}
    key = q.lower()
    with _SUGG_LOCK:
        hit = _SUGG.get(key)
    if not hit or time.time() - hit[0] > 600:
        yt = ytm()
        words, items, failed = [], [], False
        try:
            words = [w for w in (yt.get_search_suggestions(q) or [])
                     if isinstance(w, str) and w.lower() != key][:4]
        except Exception as e:
            print(f"[suggest] mots : {e}", flush=True)
        try:
            res = yt.search(q, limit=10) or []
        except Exception as e:
            print(f"[suggest] recherche : {e}", flush=True)
            res, failed = [], True
        arts, songs, seen, song_ids = [], [], set(), {}
        for r in res:
            typ = r.get("resultType")
            if typ == "artist" and r.get("browseId"):
                name = r.get("artist") or r.get("title") or ""
                if name and r["browseId"] not in seen:
                    seen.add(r["browseId"])
                    arts.append({"type": "artist", "name": name, "browseId": r["browseId"],
                                 "cover": artists.thumb(r.get("thumbnails")),
                                 "_subs": _subs(r.get("subscribers"))})
            elif typ in ("song", "video") and r.get("videoId") and r.get("title"):
                if r["videoId"] in seen:
                    continue
                seen.add(r["videoId"])
                alb = r.get("album")
                for x in r.get("artists") or []:
                    if x.get("id"):
                        song_ids[x["id"]] = song_ids.get(x["id"], 0) + 1
                songs.append({"type": "song", "videoId": r["videoId"], "title": r["title"],
                              "artist": ", ".join(x["name"] for x in (r.get("artists") or [])
                                                  if x.get("name")) or r.get("artist") or "",
                              "album": (alb.get("name") if isinstance(alb, dict) else alb) or None,
                              "cover": artists.thumb(r.get("thumbnails")),
                              "video": typ == "video", "duration": r.get("duration") or ""})
        if len(artists.compact(q)) >= 3:
            try:                                  # l'artiste tapé, même s'il n'est pas en tête
                                                  # (et pas un compte de fans qui lui ressemble)
                for r in yt.search(q, filter="artists", limit=3) or []:
                    name = r.get("artist") or r.get("title") or ""
                    if r.get("browseId") and name and r["browseId"] not in seen:
                        seen.add(r["browseId"])
                        arts.append({"type": "artist", "name": name, "browseId": r["browseId"],
                                     "cover": artists.thumb(r.get("thumbnails")),
                                     "_subs": _subs(r.get("subscribers"))})
            except Exception as e:
                print(f"[suggest] artistes : {e}", flush=True)
        cq = artists.compact(q)
        for a in arts:
            a["_sim"] = SequenceMatcher(None, cq, artists.compact(a["name"])).ratio()
        # « Twenty Øne Clique » (0,6) ne passe pas pour « twenty one pilots »
        arts = [a for a in arts if a["_sim"] >= 0.7 or cq in artists.compact(a["name"])]
        # même nom (« TWENTY ONE PILOT'S » / « Twenty One Pilots ») : le vrai est
        # celui qui signe les titres trouvés, ou le plus suivi ; un seul par nom
        arts.sort(key=lambda a: (-round(a["_sim"], 2), -song_ids.get(a["browseId"], 0),
                                 -a.get("_subs", 0)))
        once, kept = set(), []
        for a in arts:
            k = artists.compact(a["name"]).replace("s", "")
            if k not in once:
                once.add(k)
                kept.append(a)
        arts = kept
        # titre sans artiste (résultat « en tête » de YouTube Music) : c'est
        # celui qu'on a tapé, s'il est dans la recherche
        typed = next((a["name"] for a in arts if artists.compact(a["name"]) in cq
                      or cq in artists.compact(a["name"]) or a.get("_sim", 0) >= 0.9), "")
        for so in songs:
            if not so["artist"]:
                so["artist"] = typed
        arts = [{k: v for k, v in a.items() if not k.startswith("_")} for a in arts[:2]]
        items = arts + songs[:6 - len(arts)]
        hit = (time.time(), words, items)
        if not failed:                            # une panne ne vaut pas « rien trouvé »
            with _SUGG_LOCK:
                if len(_SUGG) > 400:
                    _SUGG.clear()
                _SUGG[key] = hit
    _ts, words, items = hit
    out = []
    for it in items:
        it = dict(it)
        if it["type"] == "artist":
            it["follow"] = artist_follow.artist_followed(user, it["browseId"]) or ""
        out.append(it)
    return {"q": q, "words": words, "items": out}
