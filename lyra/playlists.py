"""
Playlists de Lyrathek (utilisé par web.py).

1) IMPORT + SUIVI de playlists externes
   Un lien de playlist envoyé sur le site devient une playlist Navidrome du même
   nom, au nom de la personne. Les morceaux déjà dans Lyrathek y sont mis tout de
   suite, les autres sont téléchargés puis ajoutés à leur arrivée. Chaque nuit
   la playlist d'origine est relue : les nouveaux titres arrivent, ceux retirés
   à la source sortent de la playlist (pas de la bibliothèque).
   Sources : Spotify, Deezer, YouTube / YouTube Music, Apple Music, SoundCloud.

2) PLAYLISTS AUTOMATIQUES (chaque nuit, pour chaque compte, d'après SES écoutes
   dans Navidrome) :
     🔁 Mes incontournables   les plus écoutés
     🕰️ À redécouvrir         beaucoup écoutés avant, plus depuis 2 mois
     🆕 Nouveautés pour toi   ajouts récents d'artistes / genres écoutés
     🎲 Mix découverte        jamais écoutés, proches des goûts (change chaque semaine)

Ce module ne fait PAS d'appel Navidrome lui-même : web.py lui passe les
morceaux et applique le résultat avec le jeton de la personne. Les lecteurs
de playlists font des requêtes web publiques (aucune clé, aucun compte).
"""
import html as _html
import json
import random
import re
import subprocess
import time
import unicodedata
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher

from . import core
from .music import title_tidy
from .i18n import mark, tr

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")
PLAYLIST_LIMIT = 500                  # titres lus au plus par playlist source

SOURCES = {"spotify": "Spotify", "deezer": "Deezer", "youtube": "YouTube",
           "ytmusic": "YouTube Music", "apple": "Apple Music",
           "soundcloud": "SoundCloud"}


# =============================================================================
# 1) Détection d'un lien de playlist
# =============================================================================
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


# =============================================================================
# 2) Lecture d'une playlist -> (nom, [(artiste, titre), …])
# =============================================================================
def _get(url, timeout=25, accept=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                               "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
                                               **({"Accept": accept} if accept else {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def fetch(info, get=_get):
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


def source_cover(info, get=_get):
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
    label, tracks = core.spotify_resolve("playlist", pid)
    name = re.sub(r"^Playlist « (.*) »$", r"\1", label)
    return name, tracks[:PLAYLIST_LIMIT]


def fetch_deezer(pid, get=_get):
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
    ytm = core.ytm()
    if ytm is not None:
        try:
            pl = ytm.get_playlist(pid, limit=PLAYLIST_LIMIT)
            tracks = []
            for t in pl.get("tracks") or []:
                title = (t.get("title") or "").strip()
                artist = ", ".join(a.get("name", "") for a in (t.get("artists") or [])
                                   if a.get("name"))
                if title:
                    vid = t.get("videoId")
                    url = f"https://www.youtube.com/watch?v={vid}" if vid else ""
                    tracks.append(_tidy(artist, title) + (url,))
            if tracks:
                return pl.get("title") or "Playlist YouTube", tracks
        except Exception as e:
            print(f"[playlists] YouTube Music : {e} -> yt-dlp", flush=True)
    return fetch_ytdlp_flat(f"https://www.youtube.com/playlist?list={pid}")


def fetch_ytdlp_flat(url):
    """Liste « à plat » d'une playlist via yt-dlp (YouTube, SoundCloud…)."""
    out = subprocess.run([core.YTDLP, "--flat-playlist", "-J", "--no-warnings",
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
        tracks.append(_tidy(up, title) + (url,))
    return data.get("title") or "Playlist", tracks


def fetch_apple(url, get=_get):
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


def _tidy(artist, title):
    """« Artiste - Titre (Official Video) » publié par une chaîne -> (artiste, titre)."""
    a, t = title_tidy.tidy(artist, title)
    return (a or artist or "").strip(), (t or title).strip()


# =============================================================================
# 3) Retrouver un titre dans la bibliothèque (tolérant)
# =============================================================================
_NOISE = re.compile(
    r"\s*[\(\[][^\)\]]*\b(feat|ft|with|avec|official|video|audio|lyrics?|clip|remaster(ed)?|"
    r"version|edit|radio|explicit|visuali[sz]er)\b[^\)\]]*[\)\]]"
    r"|\s+-\s+(\d{4}\s+)?remaster(ed)?.*$|\s+-\s+radio edit$|\s+(feat|ft)\.?\s.*$", re.I)
_KEEP = re.compile(r"\b(remix|live|acoustic|slowed|sped|nightcore|instrumental|cover|mix)\b", re.I)


def norm(s):
    s = unicodedata.normalize("NFKD", (s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^\w]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def base_title(t):
    return norm(_NOISE.sub("", t or ""))


def versions(t):
    return {w.lower() for w in _KEEP.findall(t or "")}


def main_artist(a):
    return norm(re.split(r"\s*(?:,|&| feat\.? | ft\.? | x | et | and )\s*", a or "", 1)[0])


def match_score(want_artist, want_title, song):
    """0..1 : ressemblance entre un titre voulu et un morceau Navidrome."""
    bt, st = base_title(want_title), base_title(song.get("title"))
    if not bt or not st:
        return 0.0
    if versions(want_title) != versions(song.get("title")):
        return 0.0                       # remix ≠ original, live ≠ studio…
    ts = 1.0 if bt == st else SequenceMatcher(None, bt, st).ratio()
    wa, sa = main_artist(want_artist), norm(song.get("artist"))
    if not wa:
        return ts * 0.9
    if wa in sa or sa in wa:
        asc = 1.0
    else:
        asc = SequenceMatcher(None, wa, main_artist(song.get("artist"))).ratio()
    return ts * (0.55 + 0.45 * asc) if asc >= 0.6 else 0.0


def best_match(want_artist, want_title, songs, floor=0.86):
    best, score = None, 0.0
    for s in songs or []:
        sc = match_score(want_artist, want_title, s)
        if sc > score:
            best, score = s, sc
    return best if score >= floor else None


# =============================================================================
# 4) Playlists automatiques (calcul pur, à partir des morceaux d'un compte)
# =============================================================================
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
            a = main_artist(s.get("artist"))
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
           and (main_artist(s.get("artist")) in fav_artists or (set(_genres(s)) & top_genres))]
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
        a = main_artist(s.get("artist"))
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
        return [norm(x.get("name") if isinstance(x, dict) else x) for x in g if x]
    return [norm(x) for x in re.split(r"[;,/]", s.get("genre") or "") if x.strip()]


def _cap_artist(ids, songs, limit, per_artist):
    by_id = {s["id"]: s for s in songs}
    count, out = {}, []
    for i in ids:
        a = main_artist(by_id.get(i, {}).get("artist"))
        if count.get(a, 0) >= per_artist:
            continue
        count[a] = count.get(a, 0) + 1
        out.append(i)
        if len(out) >= limit:
            break
    return out


# =============================================================================
# 5) Découvertes de la semaine : musique EXTÉRIEURE à Lyrathek
# =============================================================================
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
        if norm(a.get("name")) == norm(name) or \
                SequenceMatcher(None, norm(a.get("name")), norm(name)).ratio() >= 0.9:
            return a.get("id")
    return None


def discover_candidates(songs, seed, exclude=(), get=_get, top_n=8, want=40,
                        per_artist=2):
    """songs : morceaux Subsonic du compte. Renvoie une liste ordonnée de
    {artist, title, album, cover, because} absents de Lyrathek, au plus `want`.
    [] si le compte n'a pas encore assez écouté."""
    plays, shown = {}, {}
    lib_artists = set()
    for s in songs:
        a = main_artist(s.get("artist"))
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
                n = norm(r.get("name"))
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
            k = f"{norm(artist)}|{base_title(title)}"
            if k in exclude or k in keys or best_match(artist, title, songs):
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
