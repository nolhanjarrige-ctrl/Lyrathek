"""Les 4 playlists automatiques d'un compte : un calcul, à partir de ses écoutes dans Navidrome."""
import random
import re
from datetime import datetime, timedelta, timezone

from ..i18n import mark
from . import matching

AUTO = [
    ("top", mark("🔁 Mes incontournables"), mark("Tes morceaux les plus écoutés.")),
    ("again", mark("🕰️ À redécouvrir"), mark("Tu les écoutais beaucoup… plus depuis 2 mois.")),
    ("new", mark("🆕 Nouveautés pour toi"), mark("Arrivés récemment dans Lyrathek, proches de ce que tu écoutes.")),
    ("mix", mark("🎲 Mix découverte"), mark("Jamais écoutés par toi, proches de tes goûts. Change chaque semaine.")),
]
AUTO_MIN = 5                         # en dessous : la playlist n'est pas créée


def _date(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except Exception:
        return None


def compute_auto(songs, user, now=None):
    """songs : morceaux Subsonic du compte (avec playCount / played / created /
    genre / artist). Renvoie {clé: [ids]} pour les 4 playlists automatiques."""
    now = now or datetime.now(timezone.utc)
    plays = {}                                   # artiste principal -> écoutes
    genres = {}
    for s in songs:
        pc = int(s.get("playCount") or 0)
        if pc:
            a = matching.main_artist(s.get("artist"))
            plays[a] = plays.get(a, 0) + pc
            for g in _genres(s):
                genres[g] = genres.get(g, 0) + pc
    fav_artists = {a for a, n in plays.items() if n >= 2}
    top_genres = {g for g, _ in sorted(genres.items(), key=lambda x: -x[1])[:5]}
    out = {}

    # 🔁 les plus écoutés
    played = sorted((s for s in songs if int(s.get("playCount") or 0) >= 2),
                    key=lambda s: (-int(s.get("playCount") or 0), s.get("title") or ""))
    out["top"] = _cap_artist([s["id"] for s in played], songs, 50, per_artist=6)

    # 🕰️ beaucoup écoutés, plus depuis 60 jours
    old = now - timedelta(days=60)
    again = [s for s in songs if int(s.get("playCount") or 0) >= 3
             and _date(s.get("played")) and _date(s.get("played")) < old]
    again.sort(key=lambda s: -int(s.get("playCount") or 0))
    out["again"] = _cap_artist([s["id"] for s in again], songs, 40, per_artist=4)

    # 🆕 ajoutés depuis 30 jours, d'artistes ou genres écoutés
    recent = now - timedelta(days=30)
    new = [s for s in songs if _date(s.get("created")) and _date(s.get("created")) > recent
           and (matching.main_artist(s.get("artist")) in fav_artists or (set(_genres(s)) & top_genres))]
    new.sort(key=lambda s: _date(s.get("created")), reverse=True)
    out["new"] = _cap_artist([s["id"] for s in new], songs, 50, per_artist=5)

    # 🎲 jamais écoutés, pondérés par les goûts — tirage fixe pour la semaine
    year, week, _ = now.isocalendar()
    rng = random.Random(f"{user}-{year}-{week}")
    cands = []
    for s in songs:
        if int(s.get("playCount") or 0):
            continue
        w = 0.0
        a = matching.main_artist(s.get("artist"))
        if a in plays:
            w += 3 + min(plays[a], 30) / 10
        if set(_genres(s)) & top_genres:
            w += 1.5
        if w:
            cands.append((s, w))
    picked = []
    pool = cands[:]
    while pool and len(picked) < 80:
        tot = sum(w for _, w in pool)
        r = rng.uniform(0, tot)
        acc = 0.0
        for i, (s, w) in enumerate(pool):
            acc += w
            if acc >= r:
                picked.append(s["id"])
                pool.pop(i)
                break
    out["mix"] = _cap_artist(picked, songs, 40, per_artist=3)
    return out


def _genres(s):
    g = s.get("genres")
    if isinstance(g, list) and g:
        return [matching.norm(x.get("name") if isinstance(x, dict) else x) for x in g if x]
    return [matching.norm(x) for x in re.split(r"[;,/]", s.get("genre") or "") if x.strip()]


def _cap_artist(ids, songs, limit, per_artist):
    by_id = {s["id"]: s for s in songs}
    count, out = {}, []
    for i in ids:
        a = matching.main_artist(by_id.get(i, {}).get("artist"))
        if count.get(a, 0) >= per_artist:
            continue
        count[a] = count.get(a, 0) + 1
        out.append(i)
        if len(out) >= limit:
            break
    return out
