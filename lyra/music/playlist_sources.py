"""Reconnaître et lire une playlist d'ailleurs : Spotify, Deezer, YouTube, Apple Music, SoundCloud.

Des requêtes web publiques, sans clé ni compte.
"""
import html as _html
import json
import re
import subprocess
import urllib.parse

from .. import config
from ..i18n import tr
from . import spotify, title_tidy, webpage
from .ytmusic import ytm

PLAYLIST_LIMIT = 500                  # titres lus au plus par playlist source

SOURCES = {"spotify": "Spotify", "deezer": "Deezer", "youtube": "YouTube",
           "ytmusic": "YouTube Music", "apple": "Apple Music",
           "soundcloud": "SoundCloud"}

_RE = [
    ("spotify", re.compile(r"(?:open\.spotify\.com/(?:intl-[a-z]+/)?(?:user/[^/]+/)?playlist/|"
                           r"spotify:playlist:)([A-Za-z0-9]{10,})")),
    ("deezer", re.compile(r"deezer\.com/(?:[a-z]{2}/)?playlist/(\d+)")),
    ("ytmusic", re.compile(r"music\.youtube\.com/playlist\?(?:[^\s]*&)?list=([\w-]+)")),
    ("ytmusic", re.compile(r"music\.youtube\.com/browse/VL([\w-]+)")),
    ("youtube", re.compile(r"(?:www\.|m\.)?youtube\.com/playlist\?(?:[^\s]*&)?list=([\w-]+)")),
    ("apple", re.compile(r"music\.apple\.com/([a-z]{2})/playlist/[^/\s]+/(pl\.[\w-]+)")),
    ("soundcloud", re.compile(r"(soundcloud\.com/[\w-]+/sets/[\w-]+)")),
]
_SHORT = re.compile(r"https?://(?:deezer\.page\.link|link\.deezer\.com|dzr\.page\.link|"
                    r"on\.soundcloud\.com|spotify\.link)/[\w/-]+")
_URL = re.compile(r"https?://\S+")


def detect(text, resolve=None):
    """{'source', 'id', 'url'[, 'cc']} si le texte contient un lien de playlist,
    sinon None. `resolve(url)` suit une redirection (liens courts)."""
    text = text or ""
    if resolve:
        m = _SHORT.search(text)
        if m:
            try:
                text = text.replace(m.group(0), resolve(m.group(0)))
            except Exception:
                pass
    for src, rx in _RE:
        m = rx.search(text)
        if not m:
            continue
        if src == "apple":
            return {"source": src, "cc": m.group(1), "id": m.group(2),
                    "url": _first_url(text)}
        pid = m.group(1)
        if src in ("youtube", "ytmusic") and pid.startswith(("RD", "UL", "LL")):
            return None          # mix « radio » automatique / « J'aime » privés : pas une vraie playlist
        if src == "soundcloud":
            return {"source": src, "id": pid, "url": "https://" + pid}
        return {"source": src, "id": pid, "url": _first_url(text)}
    return None


def _first_url(text):
    m = _URL.search(text or "")
    return m.group(0).rstrip(").,;!?»\"'") if m else ""


def fetch(info, get=webpage.get):
    """Lit la playlist décrite par `info` (voir detect). Renvoie (nom, [(artiste, titre[, url])]) :
    l'url (YouTube, SoundCloud) permet de télécharger LA vidéo de la playlist
    plutôt que de chercher le titre. Lève une exception lisible si illisible."""
    src = info["source"]
    if src == "spotify":
        return fetch_spotify(info["id"])
    if src == "deezer":
        return fetch_deezer(info["id"], get)
    if src in ("youtube", "ytmusic"):
        return fetch_youtube(info["id"])
    if src == "apple":
        return fetch_apple(info["url"], get)
    if src == "soundcloud":
        return fetch_ytdlp_flat(info["url"])
    raise ValueError("source non prise en charge")


def source_cover(info, get=webpage.get):
    """Adresse de la pochette de la playlist d'origine (ou None). Sans clé :
    API Deezer, oEmbed de Spotify / YouTube / SoundCloud, og:image d'Apple."""
    src, pid, url = info.get("source"), info.get("sid") or info.get("id"), info.get("url") or ""
    q = urllib.parse.quote
    try:
        if src == "deezer":
            m = json.loads(get(f"https://api.deezer.com/playlist/{pid}", timeout=15))
            return m.get("picture_xl") or m.get("picture_big")
        if src == "spotify":
            o = json.loads(get("https://open.spotify.com/oembed?url="
                               + q(f"https://open.spotify.com/playlist/{pid}"), timeout=15))
            return o.get("thumbnail_url")
        if src in ("youtube", "ytmusic"):
            o = json.loads(get("https://www.youtube.com/oembed?format=json&url="
                               + q(f"https://www.youtube.com/playlist?list={pid}"), timeout=15))
            return o.get("thumbnail_url")
        if src == "soundcloud":
            o = json.loads(get("https://soundcloud.com/oembed?format=json&url=" + q(url),
                               timeout=15))
            return o.get("thumbnail_url")
        if src == "apple":
            m = re.search(r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"',
                          get(url, timeout=15))
            return m.group(1) if m else None
    except Exception as e:
        print(f"[playlists] pochette {src} : {e}", flush=True)
    return None


def fetch_spotify(pid):
    label, tracks = spotify.resolve("playlist", pid)
    name = re.sub(r"^Playlist « (.*) »$", r"\1", label)
    return name, tracks[:PLAYLIST_LIMIT]


def fetch_deezer(pid, get=webpage.get):
    """API publique Deezer (sans clé)."""
    meta = json.loads(get(f"https://api.deezer.com/playlist/{pid}"))
    if meta.get("error"):
        raise RuntimeError(tr("Deezer : {message} (elle doit être publique)",
                              message=meta['error'].get('message', 'playlist introuvable')))
    name = meta.get("title") or "Playlist Deezer"
    tracks, index = [], 0
    while len(tracks) < PLAYLIST_LIMIT:
        page = json.loads(get(f"https://api.deezer.com/playlist/{pid}/tracks"
                              f"?index={index}&limit=100"))
        data = page.get("data") or []
        for t in data:
            title = (t.get("title") or "").strip()
            artist = ((t.get("artist") or {}).get("name") or "").strip()
            if title:
                tracks.append((artist, title))
        if not data or not page.get("next"):
            break
        index += len(data)
    return name, tracks[:PLAYLIST_LIMIT]


def fetch_youtube(pid):
    """YouTube Music d'abord (artistes propres), sinon yt-dlp (titres de vidéos)."""
    yt = ytm()
    if yt is not None:
        try:
            pl = yt.get_playlist(pid, limit=PLAYLIST_LIMIT)
            tracks = []
            for t in pl.get("tracks") or []:
                title = (t.get("title") or "").strip()
                artist = ", ".join(a.get("name", "") for a in (t.get("artists") or [])
                                   if a.get("name"))
                if title:
                    vid = t.get("videoId")
                    url = f"https://www.youtube.com/watch?v={vid}" if vid else ""
                    tracks.append(title_tidy.artist_and_title(artist, title) + (url,))
            if tracks:
                return pl.get("title") or "Playlist YouTube", tracks
        except Exception as e:
            print(f"[playlists] YouTube Music : {e} -> yt-dlp", flush=True)
    return fetch_ytdlp_flat(f"https://www.youtube.com/playlist?list={pid}")


def fetch_ytdlp_flat(url):
    """Liste « à plat » d'une playlist via yt-dlp (YouTube, SoundCloud…)."""
    out = subprocess.run([config.YTDLP, "--flat-playlist", "-J", "--no-warnings",
                          "--playlist-end", str(PLAYLIST_LIMIT), url],
                         capture_output=True, text=True, timeout=180)
    if out.returncode != 0:
        raise RuntimeError(tr("playlist illisible (privée ou supprimée ?)"))
    data = json.loads(out.stdout)
    tracks = []
    for e in data.get("entries") or []:
        title = (e.get("title") or "").strip()
        if not title or title in ("[Private video]", "[Deleted video]"):
            continue
        up = e.get("uploader") or e.get("channel") or ""
        url = e.get("url") or e.get("webpage_url") or ""
        if url and not url.startswith("http"):
            url = f"https://www.youtube.com/watch?v={e.get('id')}" if e.get("id") else ""
        tracks.append(title_tidy.artist_and_title(up, title) + (url,))
    return data.get("title") or "Playlist", tracks


def fetch_apple(url, get=webpage.get):
    """Page publique Apple Music : données JSON-LD, sinon données de la page."""
    page = get(url)
    name, tracks = None, []
    for block in re.findall(r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>',
                            page, re.S):
        try:
            d = json.loads(_html.unescape(block))
        except Exception:
            continue
        for obj in (d if isinstance(d, list) else [d]):
            if not isinstance(obj, dict):
                continue
            name = name or obj.get("name")
            for t in obj.get("track") or []:
                if isinstance(t, dict) and t.get("name"):
                    by = t.get("byArtist") or {}
                    if isinstance(by, list):
                        by = by[0] if by else {}
                    tracks.append(((by.get("name") or "").strip(), t["name"].strip()))
    if not tracks:
        m = re.search(r'<script[^>]+id="serialized-server-data"[^>]*>(.*?)</script>', page, re.S)
        if m:
            try:
                data = json.loads(_html.unescape(m.group(1)))
                seen = set()
                for it in _walk(data):
                    title, artist = it.get("title"), it.get("artistName")
                    if isinstance(title, str) and isinstance(artist, str) and title:
                        key = (artist, title)
                        if key not in seen:
                            seen.add(key)
                            tracks.append(key)
            except Exception:
                pass
    if not name:
        m = re.search(r'<meta property="og:title" content="([^"]+)"', page)
        name = _html.unescape(m.group(1)) if m else "Playlist Apple Music"
    if not tracks:
        raise RuntimeError(tr("Apple Music : titres illisibles (playlist privée ou page "
                              "changée)"))
    return name, tracks[:PLAYLIST_LIMIT]


def _walk(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)
