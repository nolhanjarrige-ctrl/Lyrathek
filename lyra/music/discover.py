"""Découvertes : des morceaux hors de Lyrathek, d'artistes proches de ceux qu'un compte écoute."""
import json
import random
import re
import time
import urllib.parse
from difflib import SequenceMatcher

from ..i18n import mark
from . import matching, webpage

# À partir des artistes les plus écoutés par le compte : artistes proches
# (« related » de l'API publique Deezer, sans compte ni clé) -> leurs titres
# phares -> ceux qui ne sont PAS déjà dans Lyrathek. Tirage stable sur la semaine.
DISCOVER_NAME = mark("🌍 Découvertes de la semaine")
DISCOVER_MIN_PLAYS = 5               # écoutes minimum du compte pour se lancer
DZ = "https://api.deezer.com"


def _dz(get, path):
    d = json.loads(get(DZ + path, timeout=15))
    if isinstance(d, dict) and d.get("error"):
        raise RuntimeError(f"Deezer : {d['error'].get('message', 'erreur')}")
    time.sleep(0.15)                 # Deezer : 50 requêtes / 5 s au plus
    return d


def _dz_artist(get, name):
    """Id Deezer de l'artiste (seulement si le nom correspond vraiment)."""
    q = urllib.parse.quote(name)
    for a in (_dz(get, f"/search/artist?q={q}&limit=5").get("data") or []):
        if matching.norm(a.get("name")) == matching.norm(name) or \
                SequenceMatcher(None, matching.norm(a.get("name")), matching.norm(name)).ratio() >= 0.9:
            return a.get("id")
    return None


def discover_candidates(songs, seed, exclude=(), get=webpage.get, top_n=8, want=40,
                        per_artist=2):
    """songs : morceaux Subsonic du compte. Renvoie une liste ordonnée de
    {artist, title, album, cover, because} absents de Lyrathek, au plus `want`.
    [] si le compte n'a pas encore assez écouté."""
    plays, shown = {}, {}
    lib_artists = set()
    for s in songs:
        a = matching.main_artist(s.get("artist"))
        if not a:
            continue
        lib_artists.add(a)
        pc = int(s.get("playCount") or 0) + (3 if s.get("starred") else 0)
        if pc:
            plays[a] = plays.get(a, 0) + pc
            shown.setdefault(a, re.split(r"\s*(?:,|&| feat\.? | ft\.? )\s*",
                                         s.get("artist") or "", 1)[0].strip())
    if sum(plays.values()) < DISCOVER_MIN_PLAYS:
        return []
    top = [a for a, _ in sorted(plays.items(), key=lambda x: -x[1])[:top_n]]
    related = {}                     # id deezer -> {name, score, because}
    for a in top:
        try:
            aid = _dz_artist(get, shown[a])
            if not aid:
                continue
            for r in (_dz(get, f"/artist/{aid}/related?limit=15").get("data") or []):
                n = matching.norm(r.get("name"))
                if not n or n in top:
                    continue
                x = related.setdefault(r["id"], {"name": r.get("name"), "score": 0,
                                                 "because": shown[a]})
                # proche de plusieurs de tes artistes = meilleur ; artiste
                # inconnu de Lyrathek = vraie découverte -> petit bonus
                x["score"] += 1.0 + (0.5 if n not in lib_artists else 0)
        except Exception as e:
            print(f"[découvertes] {shown[a]} : {e}", flush=True)
    if not related:
        return []
    rnd = random.Random(seed)
    # les mieux classés d'abord, avec un peu de hasard (stable sur la semaine)
    order = sorted(related.items(), key=lambda kv: -(kv[1]["score"] + rnd.random() * 1.5))
    exclude = set(exclude)
    pools, keys, total = [], set(), 0
    library = matching.Library(songs)
    for rid, info in order[:30]:
        if total >= want * 2:
            break
        try:
            top_tracks = _dz(get, f"/artist/{rid}/top?limit=8").get("data") or []
        except Exception as e:
            print(f"[découvertes] titres de {info['name']} : {e}", flush=True)
            continue
        rnd.shuffle(top_tracks)
        pool = []
        for t in top_tracks:
            title = (t.get("title_short") or t.get("title") or "").strip()
            artist = ((t.get("artist") or {}).get("name") or info["name"]).strip()
            if not title or int(t.get("duration") or 0) < 60:
                continue
            k = f"{matching.norm(artist)}|{matching.base_title(title)}"
            if k in exclude or k in keys or matching.best_match(artist, title, library):
                continue
            alb = t.get("album") or {}
            keys.add(k)
            pool.append({"artist": artist, "title": title, "album": alb.get("title"),
                         "cover": alb.get("cover_xl") or alb.get("cover_big"),
                         "because": info["because"], "key": k})
        if pool:
            pools.append(pool)
            total += len(pool)
    # un titre par artiste à chaque tour : la playlist mélange les artistes ;
    # au-delà de `per_artist` tours seulement s'il manque des titres
    out, rnd_i = [], 0
    while len(out) < want and any(pools):
        for pool in pools:
            if pool and (rnd_i < per_artist or total < want * 2):
                out.append(pool.pop(0))
                if len(out) >= want:
                    break
        rnd_i += 1
        if rnd_i >= per_artist and total >= want * 2:
            break
    return out
