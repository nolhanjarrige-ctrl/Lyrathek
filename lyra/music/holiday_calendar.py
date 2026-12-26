"""Playlists de fêtes et de vacances, communes à tous les comptes.

Noël, Nouvel An, Saint-Valentin, Pâques, Fête de la musique, été, Halloween :
la playlist est créée quelques jours avant et retirée quelques jours après.
Morceaux : ce qui est déjà dans la bibliothèque (mots du titre, de l'album, du
genre) et une dizaine de découvertes (playlist Deezer publique du thème).

Ce module ne fait que le calcul (dates, choix) ; jobs/holidays.py crée, remplit et retire
les playlists.
"""
import json
import re
import unicodedata
import urllib.parse
from datetime import date, datetime, timedelta

from .. import config
from ..i18n import mark, tr

DAYS_BEFORE = 7
DAYS_AFTER = 3
LIB_MAX = 60                  # morceaux de la bibliothèque au plus
DL_MAX = 10                   # découvertes téléchargées par fête et par an


def easter(y):
    """Dimanche de Pâques (calendrier grégorien)."""
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month = (h + l_ - 7 * m + 114) // 31
    day = (h + l_ - 7 * m + 114) % 31 + 1
    return date(y, month, day)


def _day(m, d):
    return lambda y: (date(y, m, d), date(y, m, d))


# clé, nom de la playlist, (début, fin) de l'événement pour l'année y,
# mots-clés (titre / album / genre), recherche Deezer, phrase d'annonce
FETES = [
    {"key": "noel", "name": mark("🎄 Noël"), "when": _day(12, 25),
     "words": ["christmas", "xmas", "noel", "santa", "jingle", "sleigh", "reindeer",
               "mistletoe", "snowman", "let it snow", "winter wonderland", "navidad",
               "feliz navidad", "weihnacht", "petit papa", "vive le vent", "douce nuit",
               "silent night", "holy night", "white christmas", "sapin"],
     "genres": ["christmas", "holiday", "noel"],
     "deezer": "noel", "msg": mark("pour les fêtes de fin d'année")},
    {"key": "nouvel-an", "name": mark("🥂 Nouvel An"), "when": _day(1, 1),
     "words": ["new year", "nouvel an", "bonne annee", "auld lang syne", "countdown",
               "celebrate", "celebration", "champagne", "midnight", "tonight",
               "party", "feel so close", "fireworks", "firework"],
     "genres": [], "deezer": "nouvel an soiree", "msg": mark("pour le réveillon")},
    {"key": "saint-valentin", "name": mark("💘 Saint-Valentin"), "when": _day(2, 14),
     "words": ["love", "amour", "valentine", "je t aime", "i love you", "my heart",
               "mon coeur", "kiss", "bisou", "darling", "baby i", "romance", "romantic",
               "amoureux", "amoureuse", "perfect", "all of me", "lover"],
     "genres": ["romance", "love"], "deezer": "saint valentin love songs",
     "msg": mark("pour la Saint-Valentin")},
    {"key": "paques", "name": mark("🐣 Pâques"), "when": lambda y: (easter(y), easter(y) + timedelta(days=1)),
     "words": ["easter", "paques", "spring", "printemps", "bunny", "lapin", "fleur",
               "flower", "sunshine", "here comes the sun", "bloom"],
     "genres": [], "deezer": "printemps", "msg": mark("pour Pâques")},
    {"key": "fete-musique", "name": mark("🎶 Fête de la musique"), "when": _day(6, 21),
     "words": ["dance", "danse", "fete", "party", "musique", "music", "festival", "dj"],
     "genres": ["dance", "edm", "electro", "house", "pop", "disco", "funk"],
     "top": True,                       # + les morceaux les plus écoutés de Lyrathek
     "deezer": "fete de la musique", "msg": mark("pour la Fête de la musique")},
    {"key": "ete", "name": mark("☀️ Été"), "when": lambda y: (date(y, 7, 1), date(y, 8, 31)),
     "words": ["summer", "ete", "sun", "soleil", "beach", "plage", "holiday", "vacances",
               "island", "ocean", "sea", "mer", "tropical", "sunny", "despacito",
               "summertime", "hot", "palm", "surf", "bikini", "sunset", "coucher de soleil"],
     "genres": ["reggaeton", "latin", "tropical", "reggae", "dancehall"],
     "deezer": "tubes de l ete", "msg": mark("pour les vacances d'été")},
    {"key": "halloween", "name": mark("🎃 Halloween"), "when": _day(10, 31),
     "words": ["halloween", "spooky", "ghost", "ghosts", "zombie", "zombies", "witch",
               "vampire", "haunted", "scary", "horror", "thriller", "nightmare",
               "monster mash", "skeleton", "pumpkin", "sorciere", "fantome", "citrouille",
               "dead", "grave", "devil", "demon", "this is halloween", "creep", "boo"],
     "genres": ["horror", "halloween", "darkwave"],
     "deezer": "halloween", "msg": mark("pour Halloween")},
]
BY_KEY = {f["key"]: f for f in FETES}


def window(f, y):
    """(début, fin) de la playlist pour l'événement de l'année y."""
    start, end = f["when"](y)
    return start - timedelta(days=DAYS_BEFORE), end + timedelta(days=DAYS_AFTER)


def active(today=None):
    """[(fête, étiquette d'année)] dont la playlist doit exister aujourd'hui."""
    today = today or datetime.now(config.timezone()).date()
    out = []
    for f in FETES:
        for y in (today.year - 1, today.year, today.year + 1):
            s, e = window(f, y)
            if s <= today <= e:
                out.append((f, str(y)))
                break
    return out


def upcoming(today=None):
    """Pour l'Admin : [{key, name, start, end, active}] dans l'ordre du calendrier."""
    today = today or datetime.now(config.timezone()).date()
    out = []
    for f in FETES:
        for y in (today.year - 1, today.year, today.year + 1):
            s, e = window(f, y)
            if e >= today:
                out.append({"key": f["key"], "name": tr(f["name"]), "start": s.isoformat(),
                             "end": e.isoformat(), "active": s <= today <= e,
                             "tag": str(y)})
                break
    out.sort(key=lambda x: x["start"])
    return out


def _n(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return " " + re.sub(r"[^a-z0-9]+", " ", s.lower()).strip() + " "


def _hits(text, words):
    return sum(1 for w in words if f" {_n(w).strip()} " in text)


def library_pick(f, songs, top_ids=(), limit=LIB_MAX):
    """Ids des morceaux de la bibliothèque qui vont avec la fête (les plus
    écoutés d'abord). top_ids : morceaux les plus écoutés de Lyrathek (pour la
    Fête de la musique)."""
    scored = []
    for s in songs:
        title, album = _n(s.get("title")), _n(s.get("album"))
        genre = _n(s.get("genre"))
        sc = 3 * _hits(title, f["words"]) + _hits(album, f["words"])
        sc += 2 * _hits(genre, f.get("genres") or [])
        if sc:
            scored.append((sc, int(s.get("playCount") or 0), s["id"]))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    ids = [i for _, _, i in scored]
    if f.get("top"):                       # mélange : thème + incontournables de Lyrathek
        mix = []
        for i, j in zip(ids, list(top_ids)):
            mix += [i, j]
        rest = ids[len(mix) // 2:] + list(top_ids)[len(mix) // 2:]
        ids = mix + rest
    out, seen = [], set()
    for i in ids:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return out[:limit]


def deezer_candidates(f, get, owned=lambda a, t: False, want=DL_MAX * 2):
    """Morceaux de la playlist Deezer publique la plus suivie sur le thème,
    absents de Lyrathek : [{artist, title, album, cover}] (les plus populaires
    d'abord)."""
    q = urllib.parse.quote(f["deezer"])
    pls = json.loads(get(f"https://api.deezer.com/search/playlist?q={q}&limit=15",
                         timeout=15)).get("data") or []
    pls = [p for p in pls if int(p.get("nb_tracks") or 0) >= 25]
    if not pls:
        return []
    best = max(pls[:10], key=lambda p: int(p.get("fans") or 0))
    data = json.loads(get(f"https://api.deezer.com/playlist/{best['id']}/tracks?limit=100",
                          timeout=15)).get("data") or []
    data.sort(key=lambda t: -int(t.get("rank") or 0))
    out, seen = [], set()
    for t in data:
        a = ((t.get("artist") or {}).get("name") or "").strip()
        ti = (t.get("title_short") or t.get("title") or "").strip()
        k = (_n(a), _n(ti))
        if not a or not ti or k in seen or owned(a, ti):
            continue
        seen.add(k)
        out.append({"artist": a, "title": ti,
                    "album": (t.get("album") or {}).get("title"),
                    "cover": (t.get("album") or {}).get("cover_xl")})
        if len(out) >= want:
            break
    return out


if __name__ == "__main__":
    for x in upcoming():
        print(x)
    print([f["name"] for f, _ in active(date(2026, 12, 27))])
