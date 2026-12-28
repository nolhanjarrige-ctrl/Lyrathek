"""Statistiques d'écoute.

Navidrome ne garde, pour chaque compte et chaque morceau, que le nombre d'écoutes et la date
de la dernière. poll() relit ces compteurs régulièrement et note chaque différence comme une
écoute datée, d'où qu'elle vienne : le lecteur du site ou une application.

Au premier relevé d'un compte, seule la dernière écoute de chaque morceau a une date connue.
Les précédentes sont gardées à part (pre = 1) : elles comptent dans « Toujours », pas dans une
période.

Le pays des artistes vient de MusicBrainz : moins d'une question par seconde, une fois par artiste.
"""
import json
import random
import re
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timedelta

from . import __version__, config
from .music.matching import norm

DB_PATH = config.DATA_DIR / "stats.db"
MUSICBRAINZ = "https://musicbrainz.org/ws/2/artist/"
AGENT = f"Lyrathek/{__version__} ( https://github.com/nolhanjarrige-ctrl/Lyrathek )"
RETRY_DAYS = 60                     # pays introuvable : on redemande après ce délai
PERIODS = ("week", "month", "year", "all")
TOP = 10
TOP_YEAR = 30                       # morceaux du bilan, à réécouter à la suite
_FEAT = re.compile(r"\s*(?:,|;|\s(?:feat|ft)\.?\s|\sfeaturing\s)\s*", re.I)
# Une virgule dans le nom ne sépare pas toujours deux artistes
_ONE_NAME = ("tyler, the creator", "earth, wind & fire", "crosby, stills", "emerson, lake", "peter, paul",
             "blood, sweat", "10,000 maniacs")


def _open():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS listens(
            user TEXT, ts INTEGER, sid TEXT, artist TEXT, partist TEXT,
            title TEXT, album TEXT, dur INTEGER, n INTEGER, pre INTEGER);
        CREATE INDEX IF NOT EXISTS l_user_ts ON listens(user, ts);
        CREATE TABLE IF NOT EXISTS snap(user TEXT, sid TEXT, cnt INTEGER, PRIMARY KEY(user, sid));
        CREATE TABLE IF NOT EXISTS artists(name TEXT PRIMARY KEY,
            country TEXT, mbid TEXT, checked INTEGER, manual INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS prefs(user TEXT PRIMARY KEY,
            public INTEGER DEFAULT 0, since INTEGER, polled INTEGER);
    """)
    return closing(conn)


def main_artist(song):
    """L'artiste principal, écrit comme dans les tags."""
    names = song.get("artists") or []
    name = (names[0].get("name") if names and isinstance(names[0], dict) else "") or song.get("artist") or ""
    if name.lower().startswith(_ONE_NAME):
        return name.strip()
    return _FEAT.split(name, maxsplit=1)[0].strip() or name.strip()


# --- Relevé des écoutes --------------------------------------------------------
def _when(text):
    try:
        return int(datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None


def poll(user, songs, now=None):
    """Note les écoutes nouvelles d'un compte, d'après ses morceaux vus par l'API Subsonic."""
    now = int(now or time.time())
    rows, snaps = [], []
    with _open() as conn:
        since, polled = conn.execute("SELECT since, polled FROM prefs WHERE user=?",
                                     (user,)).fetchone() or (None, None)
        old = dict(conn.execute("SELECT sid, cnt FROM snap WHERE user=?", (user,)))
        for s in songs:
            sid, count = s.get("id"), int(s.get("playCount") or 0)
            if not sid or old.get(sid) == count:
                continue
            snaps.append((user, sid, count))
            seen, old[sid] = old.get(sid), count         # la liste peut contenir deux fois un morceau
            new = count - (seen or 0)
            played = min(_when(s.get("played")) or 0, now)
            if new <= 0:                                 # jamais écouté, ou compteur remis à zéro
                continue
            if since and seen is None and played and played <= polled:
                continue                                 # morceau déjà compté sous un autre numéro
            what = (sid, s.get("artist") or "", main_artist(s), s.get("title") or "",
                    s.get("album") or "", int(s.get("duration") or 0))
            if since:
                rows.append((user, played or now, *what, new, 0))
            else:
                if played:
                    rows.append((user, played, *what, 1, 0))
                    new -= 1
                if new:
                    rows.append((user, 0, *what, new, 1))
        conn.executemany("INSERT INTO listens VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
        conn.executemany("INSERT INTO snap VALUES(?,?,?) ON CONFLICT(user, sid) DO UPDATE SET cnt=excluded.cnt", snaps)
        conn.execute("INSERT INTO prefs(user, since, polled) VALUES(?, ?, ?) ON CONFLICT(user) DO UPDATE "
                     "SET since=COALESCE(since, excluded.since), polled=excluded.polled", (user, now, now))
        conn.commit()
    return sum(r[8] for r in rows) if since else 0


# --- Réglages des comptes --------------------------------------------------------
def public_users():
    with _open() as conn:
        return [r[0] for r in conn.execute("SELECT user FROM prefs WHERE public=1 ORDER BY user")]


def set_public(user, on):
    with _open() as conn:
        conn.execute("INSERT INTO prefs(user, public) VALUES(?, ?) "
                     "ON CONFLICT(user) DO UPDATE SET public=excluded.public", (user, int(on)))
        conn.commit()


def forget(user):
    with _open() as conn:
        for table in ("listens", "snap", "prefs"):
            conn.execute(f"DELETE FROM {table} WHERE user=?", (user,))
        conn.commit()


# --- Pays des artistes -------------------------------------------------------------
def look_up(name, get=None):
    """(pays, identifiant) d'un artiste d'après MusicBrainz ; None si on n'en est pas sûr."""
    quoted = re.sub(r'(["\\])', r"\\\1", name)
    url = MUSICBRAINZ + "?" + urllib.parse.urlencode({"query": f'artist:"{quoted}"', "fmt": "json", "limit": 5})
    if get:
        data = get(url)
    else:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=20) as r:
            data = json.load(r)
    want = norm(name)
    for a in data.get("artists") or []:
        names = [a.get("name"), a.get("sort-name"), *(x.get("name") for x in a.get("aliases") or [])]
        if want and int(a.get("score") or 0) >= 85 and want in map(norm, names):
            return a.get("country"), a.get("id")
    return None, None


def to_look_up(limit=50):
    old = int(time.time()) - RETRY_DAYS * 86400
    with _open() as conn:
        return [r[0] for r in conn.execute(
            "SELECT l.partist FROM listens l LEFT JOIN artists a ON a.name = l.partist WHERE l.partist != '' "
            "AND (a.name IS NULL OR (a.country IS NULL AND a.manual = 0 AND a.checked < ?)) "
            "GROUP BY l.partist ORDER BY SUM(l.n) DESC LIMIT ?", (old, limit))]


def set_country(name, country, mbid=None, manual=False):
    """Un pays choisi à la main n'est plus jamais remplacé par celui de MusicBrainz."""
    country = (country or "").upper()
    if not re.fullmatch(r"[A-Z]{2}", country) or country.startswith("X") and country != "XK":
        country = None                                   # XW, XE… : « monde », « Europe »
    with _open() as conn:
        conn.execute(
            "INSERT INTO artists(name, country, mbid, checked, manual) VALUES(?,?,?,?,?) ON CONFLICT(name) DO UPDATE "
            "SET country=excluded.country, mbid=excluded.mbid, checked=excluded.checked, manual=excluded.manual "
            "WHERE excluded.manual OR NOT artists.manual",
            (name, country, mbid, int(time.time()), int(manual)))
        conn.commit()


def ask_again(name):
    """Oublie le pays d'un artiste : MusicBrainz sera interrogé de nouveau."""
    with _open() as conn:
        conn.execute("DELETE FROM artists WHERE name=?", (name,))
        conn.commit()


def fill(names, get=None, sleep=time.sleep):
    """Demande le pays de ces artistes. MusicBrainz refuse (503) dès qu'il reçoit plus d'une
    question par seconde de la même adresse : on attend de plus en plus, puis on reprend."""
    wait = 5
    for name in names:
        while True:
            sleep(random.uniform(1.5, 3))
            try:
                found = look_up(name, get)
            except Exception as e:
                if isinstance(e, urllib.error.HTTPError) and e.code in (400, 404):
                    found = None, None                   # nom que MusicBrainz ne comprend pas
                else:
                    print(f"[stats] MusicBrainz : {e} ; nouvel essai dans {wait} s", flush=True)
                    sleep(wait)
                    wait = min(wait * 2, 600)
                    continue
            wait = 5
            set_country(name, *found)
            break


def countries_loop():
    while True:
        try:
            fill(to_look_up())
        except Exception as e:
            print(f"[stats] pays : {e}", flush=True)
        time.sleep(60)


def origins():
    """Pour l'admin : les artistes écoutés et leur pays, les plus écoutés d'abord."""
    with _open() as conn:
        return [{"name": n, "country": c, "manual": bool(m)} for n, c, m in conn.execute(
            "SELECT l.partist, a.country, a.manual FROM listens l JOIN artists a ON a.name = l.partist "
            "GROUP BY l.partist ORDER BY SUM(l.n) DESC LIMIT 2000")]


# --- Lecture ---------------------------------------------------------------------
def _bounds(period, today):
    """(premier jour, jour après le dernier) d'une période ; None = depuis toujours."""
    if period == "all":
        return None, None
    if period.isdigit():
        return date(int(period), 1, 1), date(int(period) + 1, 1, 1)
    if period == "year":                                 # le mois en cours et les 11 d'avant
        return (date(today.year - 1, today.month + 1, 1) if today.month < 12 else date(today.year, 1, 1),
                today + timedelta(1))
    return today - timedelta(6 if period == "week" else 29), today + timedelta(1)


def _months(first, last):
    y, m = first.year, first.month
    while (y, m) <= (last.year, last.month):
        yield f"{y:04d}-{m:02d}"
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def _streak(days):
    """Le plus de jours d'affilée avec au moins une écoute."""
    best = run = 0
    before = None
    for d in sorted(days):
        run = run + 1 if before and d - before == timedelta(1) else 1
        best, before = max(best, run), d
    return best


def view(users, period="month", now=None):
    """Tout ce que montre la page pour ces comptes. `period` : PERIODS, ou une année (« 2026 »)."""
    tz = config.timezone()
    today = datetime.fromtimestamp(now or time.time(), tz).date()
    if not re.fullmatch(r"20\d\d", period) and period not in PERIODS:
        period = "month"
    first, end = _bounds(period, today)
    # Liste vide (p. ex. « tous les comptes publics » quand il n'y en a aucun) : « IN () »
    # est invalide en SQLite. « IN (NULL) » est valide et ne retourne rien -> stats vides.
    marks = ",".join("?" * len(users)) or "NULL"
    with _open() as conn:
        rows = conn.execute(f"SELECT ts, sid, artist, partist, title, album, dur, n, pre FROM listens "
                            f"WHERE user IN ({marks}) ORDER BY ts", users).fetchall()
        country = dict(conn.execute("SELECT name, country FROM artists"))
        since = conn.execute(f"SELECT MAX(since) FROM prefs WHERE user IN ({marks})", users).fetchone()[0]

    artists, tracks, albums, places, pending = Counter(), Counter(), Counter(), {}, set()
    days, hours, info, covers, years = Counter(), [[0] * 24 for _ in range(7)], {}, {}, set()
    met, recent, listens, seconds = {}, [], 0, 0
    for ts, sid, artist, name, title, album, dur, n, pre in rows:
        t = None if pre else datetime.fromtimestamp(ts, tz)
        met.setdefault(name, t and t.date())             # les écoutes sans date passent d'abord
        if t:
            years.add(t.year)
        if first and (not t or not first <= t.date() < end):
            continue
        listens, seconds = listens + n, seconds + n * dur
        key = (norm(artist), norm(title)) if norm(title) else sid
        tracks[key] += n
        info[key] = {"id": sid, "title": title, "artist": artist}
        if name:
            artists[name] += n
            if name not in country:
                pending.add(name)
            places.setdefault(country.get(name) or "?", Counter())[name] += n
        if album:
            albums[album, name] += n
            covers[album, name] = sid
        if t:
            days[t.date()] += n
            hours[t.weekday()][t.hour] += n
            recent.append({"id": sid, "ts": ts, "title": title, "artist": artist})

    if period in ("week", "month"):
        unit = "day"
        activity = [[str(d), days[d]] for d in (first + timedelta(i) for i in range((end - first).days))]
    else:
        unit = "month"
        by_month = Counter()
        for d, n in days.items():
            by_month[f"{d:%Y-%m}"] += n
        start = first or min(days, default=today)
        activity = [[m, by_month[m]] for m in _months(start, (end - timedelta(1)) if end else today)]
        if len(activity) > 36:
            unit, by_year = "year", Counter()
            for m, n in activity:
                by_year[m[:4]] += n
            activity = [list(x) for x in by_year.items()]
    out = {
        "period": period, "listens": listens, "minutes": round(seconds / 60),
        "artists_n": len(artists), "tracks_n": len(tracks), "since": since, "years": sorted(years, reverse=True),
        "artists": artists.most_common(TOP),
        "tracks": [{**info[k], "n": n} for k, n in tracks.most_common(TOP_YEAR if period.isdigit() else TOP)],
        "albums": [{"id": covers[k], "name": k[0], "artist": k[1], "n": n} for k, n in albums.most_common(TOP)],
        "countries": {c: {"n": sum(a.values()), "artists": a.most_common(8)} for c, a in places.items()},
        "pending": len(pending) if config.ARTIST_COUNTRIES else 0,
        "activity": activity, "unit": unit, "hours": hours, "recent": recent[:-16:-1],
    }
    if period.isdigit() and days:
        day, n = max(days.items(), key=lambda x: (x[1], x[0]))
        out["best"] = {"day": str(day), "n": n, "streak": _streak(days),
                       "new": sum(1 for a in artists if met[a] and first <= met[a])}
    return out


def alike(user, others):
    """Comptes publics aux goûts proches : [{user, percent, artists}], le plus proche d'abord."""
    if not others:
        return []
    likes = {}
    with _open() as conn:
        for who, name, n in conn.execute(
                f"SELECT user, partist, SUM(n) FROM listens WHERE partist != '' AND user IN "
                f"({','.join('?' * (len(others) + 1))}) GROUP BY user, partist", [user, *others]):
            likes.setdefault(who, {})[name] = n ** .5    # un artiste écouté en boucle n'écrase pas les autres
    mine, out = likes.get(user) or {}, []
    for who in others:
        theirs = likes.get(who) or {}
        both = sorted(mine.keys() & theirs.keys(), key=lambda a: mine[a] * theirs[a], reverse=True)
        if both and min(len(mine), len(theirs)) >= 5:
            size = (sum(v * v for v in mine.values()) * sum(v * v for v in theirs.values())) ** .5
            out.append({"user": who, "percent": round(100 * sum(mine[a] * theirs[a] for a in both) / size),
                        "artists": both[:3]})
    return sorted(out, key=lambda x: -x["percent"])
