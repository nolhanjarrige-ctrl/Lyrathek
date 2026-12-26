"""Retrouver la version exacte d'un extrait : remix, funk, slowed, sped up…

Shazam connaît surtout les sorties officielles. Pour le reste, on cherche avec les mots qu'on a
(titre reconnu, légende du clip, indice de la personne) sur YouTube et SoundCloud, on écoute les
résultats, et on garde celui qui a vraiment le même son (same_sound.py).
"""
import json
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .. import config
from . import download, same_sound, style, title_tidy
from .ytmusic import ytm

LISTEN = 8                           # morceaux écoutés au plus pour un extrait
WITH_STYLE = 4                       # … de plus quand on a deviné le style du son
MORE = 3                             # … et de plus quand on a trouvé le même à une autre vitesse
SECONDS = (20, 600)                  # ni un autre extrait, ni un mix d'une heure
GIVE_UP = 3                          # échecs de suite : la source nous refuse

STYLE = re.compile(r"\b(funk|phonk|montagem|mtg|remix|mashup|bootleg|slowed|reverb|sped|speed|nightcore|hardtekk?"
                   r"|jersey|edit|mix|version)\b", re.I)


@dataclass
class Found:
    same: dict | None = None                     # la version exacte
    close: list = field(default_factory=list)    # sinon, les propositions, la meilleure d'abord


def around(artist, title, speed=None):
    """Les recherches autour d'un titre reconnu, selon la vitesse de l'extrait."""
    name = f"{artist or ''} {title or ''}".strip()
    if not name:
        return []
    if speed:
        return [f"{name} {w}" for w in (("sped up", "nightcore", "remix") if speed > 1
                                        else ("slowed reverb", "slowed", "remix"))]
    return [name, f"{name} remix", f"{name} funk"]


def from_words(text):
    """Les recherches pour ce que la personne a écrit."""
    text = re.sub(r"\s+", " ", text).strip()
    return [text] if STYLE.search(text) else [text, f"{text} remix", f"{text} funk"]


def with_style(queries, path):
    """Les mêmes recherches, avec celles du style deviné juste après la première. Rien ne change
    si elle dit déjà un style : la personne ou la légende le sait mieux."""
    if not queries or STYLE.search(queries[0]):
        return queries
    return [queries[0], *(f"{queries[0]} {w}" for w in style.words(path)), *queries[1:]]


def _youtube(query):
    yt = ytm()
    out = []
    for kind in ("songs", "videos") if yt else ():
        try:
            rows = yt.search(query, filter=kind, limit=5)[:5]
        except Exception as e:
            print(f"[versions] YouTube Music : {e}", flush=True)
            continue
        for r in rows:
            if not (r.get("videoId") and r.get("title")):
                continue
            artist = ", ".join(a["name"] for a in r.get("artists") or [] if a.get("name"))
            title = r["title"]
            if kind == "videos":
                artist, title = title_tidy.artist_and_title(artist, title)
            album = r.get("album") if isinstance(r.get("album"), dict) else {}
            out.append({"artist": artist, "title": title, "album": (album or {}).get("name"),
                        "cover": ((r.get("thumbnails") or [{}])[-1]).get("url"), "videoId": r["videoId"],
                        "seconds": r.get("duration_seconds")})
    return out


def _soundcloud(query):
    try:
        p = download.run([config.YTDLP, "--no-warnings", "--flat-playlist", "-J", f"scsearch5:{query}"], timeout=60)
        rows = json.loads(p.stdout).get("entries") or [] if p.returncode == 0 else []
    except Exception as e:
        print(f"[versions] SoundCloud : {e}", flush=True)
        return []
    out = []
    for r in rows:
        url = r.get("webpage_url") or r.get("url") or ""
        if not (r.get("title") and url.startswith("https://")):
            continue
        artist, title = title_tidy.artist_and_title(r.get("uploader") or "", r["title"])
        out.append({"artist": artist, "title": title, "album": None, "videoId": None, "url": url,
                    "cover": ((r.get("thumbnails") or [{}])[-1]).get("url"), "seconds": r.get("duration")})
    return out


def _candidates(query):
    """Les résultats des deux sites, en alternance : SoundCloud a les remix que YouTube n'a pas."""
    a, b = _youtube(query), _soundcloud(query)
    mixed = [x for k in range(max(len(a), len(b))) for x in (*a[2 * k:2 * k + 2], *b[k:k + 1])]
    return [c for c in mixed if not c["seconds"] or SECONDS[0] <= c["seconds"] <= SECONDS[1]]


def _key(c):
    return c["videoId"] or c["url"]


def _sound(c, folder):
    """Le son d'un résultat, dans la qualité la plus légère : il ne sert qu'à comparer."""
    url = c.get("url") or f"https://www.youtube.com/watch?v={c['videoId']}"
    p = download.run([config.YTDLP, "-f", "worstaudio/worst", *download.ytdlp_common(), *download.ONE_SONG,
                      "--max-filesize", "40M", "-o", str(Path(folder) / "son.%(ext)s"), url], timeout=120)
    files = [f for f in Path(folder).glob("son.*") if f.suffix != ".part"]
    if p.returncode or not files:
        raise RuntimeError((p.stderr or "rien reçu").strip()[-200:])
    return files[0]


def find(path, queries):
    """Cherche la version de l'extrait `path` parmi les résultats de ces recherches."""
    if not (config.COMPARE and queries and same_sound.available()):
        return Found()
    clip = same_sound.Clip(path)
    if not clip.ways:
        return Found()
    queries = [q.strip() for q in queries if q.strip()]
    styled = with_style(queries, path)
    limit = LISTEN + WITH_STYLE * (styled != queries)
    queries, asked, seen = list(dict.fromkeys(styled)), 0, set()
    todo, heard, failed = [], [], 0
    expanded = False
    while asked < limit and failed < GIVE_UP:
        while not todo and queries:
            todo = [c for c in _candidates(queries.pop(0)) if _key(c) not in seen][:4]
        if not todo:
            break
        c = todo.pop(0)
        if _key(c) in seen:
            continue
        seen.add(_key(c))
        asked += 1
        try:
            with tempfile.TemporaryDirectory(dir=config.TMP_DIR) as tmp:
                song = same_sound.fingerprint(_sound(c, tmp))
            if not song:
                raise RuntimeError("son illisible")
        except Exception as e:
            failed += 1
            print(f"[versions] {_key(c)} : {e}", flush=True)
            continue
        failed = 0
        error, speed = clip.compare(song)
        print(f"[versions] {c['artist']} — {c['title']} : {error:.0%} de différence, vitesse ×{speed}", flush=True)
        c = {k: v for k, v in c.items() if k != "seconds"}
        if error <= same_sound.SAME and abs(speed - 1) <= same_sound.SAME_SPEED:
            return Found(same=c)
        related = error <= same_sound.RELATED
        heard.append((error if related else 1, c))
        if related and not expanded:
            # Le bon morceau, à une autre vitesse : la version accélérée ou ralentie existe peut-être
            expanded, limit = True, max(limit, asked + MORE)
            todo, queries = [], around(c["artist"], c["title"], speed) + queries
    return Found(close=[c for _e, c in sorted(heard, key=lambda x: x[0])][:3])
