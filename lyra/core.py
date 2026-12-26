"""Le cœur de Lyrathek : d'une demande à un morceau rangé.

  1. IDENTIFIER   artiste et titre, d'après le texte, le lien ou le son.
  2. VÉRIFIER     sur YouTube Music, iTunes et Deezer : tags propres, pochette
                  et score de confiance.
  3. TÉLÉCHARGER  ce morceau précis, pas une vidéo au hasard.
  4. TAGUER       titre, artiste, album, pochette.
  5. RANGER       confiance haute : rangé tout de suite dans la bibliothèque
                  (library.py). Confiance basse : la personne choisit, valide
                  ou corrige, et rien n'entre sans son accord. Rien
                  d'identifiable : on ne devine pas, on demande le titre.

Ce module ne connaît ni le site ni les comptes : il prévient la personne par
`send`, que le site branche avec `set_notifier`.
"""
import json
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

from . import __version__, config
from .music import cover_art, library, pace, shazam_id, smart_search, title_tidy
from .i18n import mark, tr
from .navidrome import call as nd_call

# --- Réglages (config.py) et fichiers d'état ---------------------------------
TMPDIR = str(config.TMP_DIR)
YTDLP = config.YTDLP
SC_TRIES = config.SOUNDCLOUD_TRIES
CONF_HIGH = config.CONFIDENCE
TITLE_FLOOR = config.TITLE_FLOOR
SPOTIFY_MAX = config.SPOTIFY_MAX
LB_USER = config.LISTENBRAINZ_USER
PENDING_DIR = config.DATA_DIR / "pending"
PENDING_FILE = config.DATA_DIR / "pending.json"
ADDED_FILE = config.DATA_DIR / "added.json"
ADDED_KEEP = 5000                    # ajouts gardés dans l'historique
TASTE_TTL = 6 * 3600                 # rafraîchissement des artistes connus

CLIP = ("tiktok.com", "vm.tiktok.com", "instagram.com", "x.com", "twitter.com",
        "facebook.com", "fb.watch")
URL_RE = re.compile(r"https?://[^\s]+")

# --- YouTube Music et ressemblance --------------------------------------------
_YTM = {"client": None, "tried": 0.0}
_YTM_LOCK = threading.Lock()


def ytm():
    """Client YouTube Music (recherche publique, sans compte), ou None si le
    service ne répond pas : on réessaie au plus une fois par minute."""
    with _YTM_LOCK:
        if _YTM["client"] is None and time.time() - _YTM["tried"] > 60:
            _YTM["tried"] = time.time()
            try:
                from ytmusicapi import YTMusic
                _YTM["client"] = YTMusic()
            except Exception as e:
                print(f"[lyra] YouTube Music indisponible ({e}) -> iTunes / Deezer "
                      "seuls pour l'instant", flush=True)
        return _YTM["client"]


def shazam_ok():
    return shazam_id.available()


try:
    from rapidfuzz import fuzz

    def similarity(a, b):
        return int(fuzz.token_set_ratio(a or "", b or ""))
except Exception:
    from difflib import SequenceMatcher

    def similarity(a, b):
        return int(SequenceMatcher(None, (a or "").lower(), (b or "").lower())
                   .ratio() * 100)


# --- Messages à la personne ---------------------------------------------------
_NOTIFIER = {"fn": None}


def set_notifier(fn):
    """fn(compte, texte, boutons) : boutons = [{"text", "data"}] ou None."""
    _NOTIFIER["fn"] = fn


def send(user, text, buttons=None):
    if _NOTIFIER["fn"]:
        return _NOTIFIER["fn"](user, text, buttons)
    print(f"[{user}] {text}", flush=True)
    return None


# --- yt-dlp -----------------------------------------------------------------
def run(cmd, timeout=300):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def ytdlp_common():
    args = ["--no-warnings", "--retries", "5", "--fragment-retries", "5",
            "--sleep-requests", "1"]
    if config.YT_PLAYER_CLIENTS:
        args += ["--extractor-args", f"youtube:player_client={config.YT_PLAYER_CLIENTS}"]
    if config.YTDLP_COOKIES:
        args += ["--cookies", config.YTDLP_COOKIES]
    return args


def yt_search_urls(query, n=5):
    """Jusqu'à n URLs 'watch?v=...' pour `query`, lues sur la page de résultats
    publique (contourne le 403 de l'API interne de yt-dlp depuis cette IP). On
    en garde plusieurs pour sauter un résultat qui échoue (Première, supprimé)."""
    q = urllib.parse.quote_plus(query)
    url = f"https://www.youtube.com/results?search_query={q}"
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Accept-Language": "en-US,en;q=0.9",
    })
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            page = r.read().decode("utf-8", "replace")
    except Exception as e:
        print(f"[yt] recherche échouée « {query} » : {e}", flush=True)
        return []
    seen, ids = set(), []
    for m in re.finditer(r'"videoId":"([A-Za-z0-9_-]{11})"', page):
        v = m.group(1)
        if v not in seen:
            seen.add(v)
            ids.append(v)
        if len(ids) >= n:
            break
    return [f"https://www.youtube.com/watch?v={v}" for v in ids]


def soundcloud_urls(query, n):
    cmd = [YTDLP, "--no-warnings", "--flat-playlist", "--print", "url",
           f"scsearch{max(1, n)}:{query}"]
    p = run(cmd, timeout=60)
    if p.returncode != 0:
        return []
    return [u.strip() for u in p.stdout.splitlines()
            if u.strip().startswith("http")]


def _ytdlp_once(spec, outdir):
    """Un seul essai yt-dlp -> chemin du mp3 ou exception. Nom temporaire neutre
    (on renommera proprement ensuite à partir des tags vérifiés)."""
    is_search = spec.startswith("scsearch") or spec.startswith("ytsearch")
    tmpl = str(Path(outdir) / "dl_%(id)s.%(ext)s")
    cmd = [YTDLP, "-f", "bestaudio/best",
           "-x", "--audio-format", "mp3", "--audio-quality", "0",
           *ytdlp_common()]
    if not is_search:
        cmd.append("--no-playlist")
    cmd += ["-o", tmpl, spec]
    p = run(cmd, timeout=300)
    if p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout or tr("yt-dlp a échoué"))[-500:])
    out = sorted(Path(outdir).glob("*.mp3"), key=lambda x: x.stat().st_mtime)
    if not out:
        raise RuntimeError("aucun mp3 produit")
    return out[-1]


def download_audio(download_specs, outdir):
    """Essaie plusieurs sources dans l'ordre jusqu'à obtenir un mp3.
    `download_specs` = liste d'URLs directes et/ou de 'ytsearch:'/'scsearch:'.
    Renvoie le chemin du mp3 ou lève la dernière exception."""
    last = None
    for spec in download_specs:
        try:
            if spec.startswith("ytsearch1:"):          # via page de résultats
                for yt_url in yt_search_urls(spec[len("ytsearch1:"):], 5):
                    try:
                        return _ytdlp_once(yt_url, outdir)
                    except Exception as e:
                        last = e
                        print(f"[yt] essai suivant ({e})", flush=True)
                continue
            if spec.startswith("scsearch"):
                n = SC_TRIES
                for url in soundcloud_urls(spec.split(":", 1)[1], n):
                    try:
                        return _ytdlp_once(url, outdir)
                    except Exception as e:
                        last = e
                continue
            return _ytdlp_once(spec, outdir)            # URL directe
        except Exception as e:
            last = e
            print(f"[dl] échec « {spec[:60]} » : {e}", flush=True)
    raise last or RuntimeError(tr("aucune source téléchargeable"))


def test_download():
    """Essaie un tout petit téléchargement (10 Ko d'une vidéo publique, la
    première de YouTube). Renvoie None si tout va bien, sinon la raison."""
    with tempfile.TemporaryDirectory(dir=TMPDIR) as tmp:
        try:
            p = run([YTDLP, "--test", "-f", "bestaudio/best", "--no-playlist", *ytdlp_common(),
                     "-o", str(Path(tmp) / "test.%(ext)s"),
                     "https://www.youtube.com/watch?v=jNQXAC9IVRw"], timeout=90)
        except subprocess.TimeoutExpired:
            return tr("trop long (timeout)")
    if p.returncode == 0:
        return None
    err = p.stderr or p.stdout or ""
    print(f"[dl] essai refusé : {err.strip()[-300:]}", flush=True)
    if re.search(r"name resolution|name or service|network is unreachable|connection refused"
                 r"|tunnel connection failed", err, re.I):
        return tr("YouTube est injoignable depuis ce serveur")
    return fail_reason(err)


# --- Métadonnées source : extrait (TikTok/Short) ----------------------------
_SONG_RE = re.compile(
    r"(?:nom\s+de\s+la\s+(?:chanson|musique)|chanson|musique|titre|song\s*name"
    r"|song|music|title|track)\s*[:\-–]\s*(.+)", re.I)
_GENERIC_SOUND = [
    "original sound", "original audio", "âm thanh gốc", "som original",
    "suono originale", "originalton", "sonido original", "son original",
    "sunet original", "sonido oficial", "오리지널 사운드", "オリジナル楽曲",
    "オリジナル音源", "原声", "原聲",
]


def _clean_song(s):
    s = re.sub(r"#\w+", " ", s or "")
    s = re.sub(r"\s+", " ", s).strip(" -–—•|.\"'")
    return s if 2 <= len(s) <= 80 else None


def _song_from_text(text):
    if not text:
        return None
    for line in text.splitlines():
        mm = _SONG_RE.search(line)
        if mm:
            c = _clean_song(mm.group(1))
            if c:
                return c
    for line in text.splitlines():
        tail = line.split("|")[-1]
        if "|" in line and " - " in tail:
            c = _clean_song(tail)
            if c and " - " in c:
                return c
    return None


def _is_generic_sound(track, uploader=""):
    s = (track or "").lower()
    if not s:
        return True
    if any(g in s for g in _GENERIC_SOUND):
        return True
    up = (uploader or "").strip().lower()
    if len(up) >= 3 and up in s:
        return True
    return False


def _strip_uploader(s, uploader):
    if not s or not uploader or len(uploader.strip()) < 3:
        return (s or "").strip()
    up = uploader.strip().lower()
    parts = re.split(r"\s+[-–]\s+", s)
    kept = [p for p in parts if up not in p.lower()]
    return " - ".join(kept).strip()


def clip_to_query(url):
    """Extrait (TikTok/Insta/Short) -> chaîne « artiste titre » ou titre, ou None."""
    try:
        p = run([YTDLP, "--skip-download", "-J", *ytdlp_common(), url], timeout=90)
    except Exception:
        return None
    if p.returncode != 0 or not p.stdout.strip():
        return None
    try:
        d = json.loads(p.stdout)
    except Exception:
        return None
    track = (d.get("track") or "").strip()
    artist = (d.get("artist") or "").strip()
    uploader = (d.get("uploader") or d.get("channel") or d.get("uploader_id") or "")
    cand = _strip_uploader(track, uploader) if track and track.lower() != "na" else ""
    if cand and not _is_generic_sound(cand):
        up = (uploader or "").strip().lower()
        if (artist and artist.lower() != "na"
                and not _is_generic_sound(artist, uploader)
                and (not up or up not in artist.lower())):
            return f"{artist} {cand}".strip()
        return cand
    return (_song_from_text(d.get("description") or "")
            or _song_from_text(d.get("title") or ""))


def resolve_url(url):
    """Suit les redirections (vm.tiktok.com/… -> www.tiktok.com/@x/photo/…)."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.geturl()
    except Exception as e:
        print(f"[tiktok] redirection non suivie : {e}", flush=True)
        return url


# --- TikTok : lecture de la page (posts « Photo » / diaporamas) -------------
_UA_DESKTOP = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")


def tiktok_page_music(url):
    """Lit la page TikTok (marche aussi pour les posts Photo que yt-dlp ne
    gère pas). Renvoie {"title","artist","original","play_url","uploader"}
    ou None."""
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": _UA_DESKTOP, "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8"})
        with urllib.request.urlopen(req, timeout=25) as r:
            html = r.read().decode("utf-8", "replace")
    except Exception as e:
        print(f"[tiktok] page illisible : {e}", flush=True)
        return None
    data = None
    for sid in ("__UNIVERSAL_DATA_FOR_REHYDRATION__", "SIGI_STATE", "__NEXT_DATA__"):
        m = re.search(rf'<script[^>]+id="{sid}"[^>]*>(.*?)</script>', html, re.S)
        if m:
            try:
                data = json.loads(m.group(1))
                break
            except Exception:
                pass
    if data is None:
        print("[tiktok] données de page absentes (anti-bot ?)", flush=True)
        return None
    item = _find_key(data, "itemStruct") or {}
    music = item.get("music") or _find_key(data, "music") or {}
    if not isinstance(music, dict) or not music.get("title"):
        code = _find_key(data, "statusCode")
        print(f"[tiktok] pas d'info musique dans la page (statusCode={code})",
              flush=True)
        return None
    print(f"[tiktok] page : « {music.get('title')} » / {music.get('authorName')} "
          f"(original={music.get('original')})", flush=True)
    author = item.get("author") or {}
    return {"title": (music.get("title") or "").strip(),
            "artist": (music.get("authorName") or "").strip(),
            "original": bool(music.get("original")),
            "play_url": music.get("playUrl") or None,
            "uploader": (author.get("uniqueId") or author.get("nickname") or "")
            if isinstance(author, dict) else ""}


def tiktok_fallback(url, reply):
    """Shazam n'a rien donné (ou rien à écouter) : on lit la page TikTok.
    1) étiquette musique officielle si ce n'est pas un « son original » ;
    2) sinon on télécharge le son du post et on le passe à Shazam.
    Renvoie (artiste, titre) ou None."""
    mu = tiktok_page_music(url)
    if not mu:
        return None
    if (not mu["original"] and not _is_generic_sound(mu["title"], mu["uploader"])
            and mu["artist"] and not _is_generic_sound(mu["artist"], mu["uploader"])):
        reply(tr("🎯 Reconnu (TikTok) : {artist} — {title}",
                 artist=mu['artist'], title=mu['title']))
        return mu["artist"], mu["title"]
    if mu["play_url"] and shazam_ok():
        try:
            with tempfile.TemporaryDirectory(dir=TMPDIR) as tmp:
                f = Path(tmp) / "son.mp3"
                req = urllib.request.Request(mu["play_url"], headers={
                    "User-Agent": _UA_DESKTOP, "Referer": "https://www.tiktok.com/"})
                with urllib.request.urlopen(req, timeout=60) as r:
                    f.write_bytes(r.read())
                hit = shazam_id.recognize_file(f)
            if hit and hit.get("sure") is False:
                hit = None                       # pas sûr : on ne devine pas
            if hit:
                reply(tr("🎯 Reconnu : {artist} — {title}{note}",
                         artist=hit['artist'], title=hit['title'], note=_speed_note(hit)))
                return hit["artist"] or None, hit["title"]
        except Exception as e:
            print(f"[tiktok] son du post : {e}", flush=True)
    return None


_YT_ID = re.compile(r"(?:v=|youtu\.be/|/shorts/|/embed/)([A-Za-z0-9_-]{11})")


def _yt_id(url):
    """Extrait l'ID d'une vidéo YouTube (watch?v=, youtu.be/, shorts/, et aussi
    music.youtube.com/watch?v=…&list=…). None si introuvable."""
    m = _YT_ID.search(url or "")
    return m.group(1) if m else None


def _youtube_oembed(url):
    """Titre + chaîne via l'API oEmbed PUBLIQUE de YouTube. Fiable et surtout
    PAS soumise à l'anti-bot (contrairement à yt-dlp -J) : c'est notre filet
    quand yt-dlp est bloqué. On normalise d'abord en URL canonique
    www.youtube.com/watch?v=… (l'oEmbed refuse music.youtube.com et le &list=).
    Renvoie (titre, auteur) ou (None, None)."""
    vid = _yt_id(url)
    watch = f"https://www.youtube.com/watch?v={vid}" if vid else url
    try:
        api = ("https://www.youtube.com/oembed?format=json&url="
               + urllib.parse.quote(watch, safe=""))
        req = urllib.request.Request(api, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            d = json.loads(r.read().decode("utf-8"))
        return (d.get("title") or None), (d.get("author_name") or None)
    except Exception:
        return None, None


def media_meta(url):
    """(titre, uploader) d'une vidéo YouTube/SoundCloud, pour amorcer la
    recherche. yt-dlp d'abord ; si ça échoue (anti-bot, erreur), on retombe sur
    l'oEmbed YouTube pour avoir au moins le titre de la vidéo."""
    title = uploader = None
    try:
        p = run([YTDLP, "--skip-download", "-J", *ytdlp_common(), url], timeout=90)
        if p.returncode == 0 and p.stdout.strip():
            d = json.loads(p.stdout)
            title = (d.get("track") or d.get("title") or "").strip() or None
            uploader = (d.get("artist") or d.get("uploader")
                        or d.get("channel") or "").strip() or None
    except Exception:
        pass
    # Filet oEmbed : yt-dlp n'a rien donné -> on lit le titre autrement.
    if not title and ("youtube.com" in url or "youtu.be" in url):
        t, a = _youtube_oembed(url)
        title = title or t
        uploader = uploader or a
    return title, uploader


_RE_HASH = re.compile(r"#\w+")


def _clean_seed(t):
    if not t:
        return None
    t = _RE_HASH.sub(" ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t or None


# Nettoyage des amorces de liens directs (NCS, chaînes Nightcore…) :
# voir title_tidy.py.
def tidy_direct_seed(uploader, title):
    return title_tidy.tidy(uploader, _clean_seed(title))


# --- VÉRIFICATION : iTunes / Deezer (sans clé, vérifiés) --------------------
ART_MIN = 72


def _match_score(q_artist, q_title, r_artist, r_title):
    want = f"{q_artist or ''} {q_title or ''}".strip()
    got = f"{r_artist or ''} {r_title or ''}".strip()
    s = similarity(want, got)
    if q_title:
        s = max(s, similarity(q_title, r_title) - 4)
    return s


def itunes_lookup(artist, title):
    """Renvoie dict {artist,title,album,cover} vérifié ou None."""
    term = f"{artist or ''} {title or ''}".strip()
    if not term:
        return None
    q = urllib.parse.quote(term)
    url = (f"https://itunes.apple.com/search?term={q}"
           f"&media=music&entity=song&limit=5")
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception:
        return None
    best, best_s = None, -1
    for res in data.get("results") or []:
        s = _match_score(artist, title, res.get("artistName"), res.get("trackName"))
        if s > best_s:
            best_s, best = s, res
    if not best or best_s < ART_MIN:
        return None
    art = best.get("artworkUrl100") or best.get("artworkUrl60")
    cover = (art.replace("100x100bb", "600x600bb").replace("60x60bb", "600x600bb")
             if art else None)
    return {"artist": best.get("artistName"), "title": best.get("trackName"),
            "album": best.get("collectionName"), "cover": cover, "score": best_s}


def deezer_lookup(artist, title):
    term = f"{artist or ''} {title or ''}".strip()
    if not term:
        return None
    q = urllib.parse.quote(term)
    url = f"https://api.deezer.com/search?q={q}&limit=5"
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception:
        return None
    best, best_s = None, -1
    for res in data.get("data") or []:
        r_artist = (res.get("artist") or {}).get("name", "")
        s = _match_score(artist, title, r_artist, res.get("title"))
        if s > best_s:
            best_s, best = s, res
    if not best or best_s < ART_MIN:
        return None
    alb = best.get("album") or {}
    cover = alb.get("cover_xl") or alb.get("cover_big") or alb.get("cover")
    return {"artist": (best.get("artist") or {}).get("name"),
            "title": best.get("title"), "album": alb.get("title"),
            "cover": cover, "score": best_s}


# --- Bibliothèque (Navidrome) + goûts (ListenBrainz) ------------------------
_n = smart_search.norm


RECENT_OWNED = 2 * 86400


def _owned_word(own):
    return (tr("Déjà demandé récemment (il arrive dans l'application)")
            if own and own.get("recent") else tr("Déjà dans Lyrathek"))


def already_owned(artist, title, recent=True):
    """Le morceau est-il déjà dans Lyrathek ? Titre identique (normalisé) ET artiste
    principal présent. « selfish girl (extended) » ≠ « selfish girl »."""
    if not title:
        return None
    want_t = _n(title)
    want_a = _n(re.split(r"\s*(?:,|&| feat\.? | ft\.? | x )\s*", artist or "")[0])
    # Ajouté il y a moins de 2 jours mais pas encore indexé par Navidrome :
    # c'est aussi « déjà là » (sinon une 2e demande crée un doublon « (1) »).
    if recent:
        for e in reversed(_load_added()):
            if time.time() - e.get("ts", 0) > RECENT_OWNED:
                break
            if (not e.get("undone") and _n(e.get("title")) == want_t
                    and (not want_a or want_a in _n(e.get("artist")))):
                return {"artist": e.get("artist"), "title": e.get("title"),
                        "recent": True}
    try:
        res = nd_call("search3", query=title, songCount=25,
                      artistCount=0, albumCount=0)
    except Exception as e:
        print(f"[nd] recherche impossible : {e}", flush=True)
        return None
    for song in (res.get("searchResult3") or {}).get("song") or []:
        if _n(song.get("title")) != want_t:
            continue
        if not want_a or want_a in _n(song.get("artist")):
            return song
    return None


_TASTE = {"ts": 0.0, "lib": set(), "lb": set()}


def _refresh_taste():
    if time.time() - _TASTE["ts"] < TASTE_TTL:
        return
    _TASTE["ts"] = time.time()
    try:
        idx = (nd_call("getArtists").get("artists") or {}).get("index") or []
        _TASTE["lib"] = {_n(a.get("name")) for i in idx
                         for a in (i.get("artist") or [])}
    except Exception as e:
        print(f"[goûts] Navidrome : {e}", flush=True)
    if LB_USER:
        try:
            url = (f"https://api.listenbrainz.org/1/stats/user/"
                   f"{urllib.parse.quote(LB_USER)}/artists?count=100&range=all_time")
            req = urllib.request.Request(url, headers={"User-Agent": f"Lyrathek/{__version__}"})
            with urllib.request.urlopen(req, timeout=15) as r:
                body = r.read().decode("utf-8")
            arts = (json.loads(body).get("payload") or {}).get("artists") or [] if body else []
            _TASTE["lb"] = {_n(a.get("artist_name")) for a in arts}
        except Exception as e:
            print(f"[goûts] ListenBrainz : {e}", flush=True)
    print(f"[goûts] {len(_TASTE['lib'])} artistes en biblio, "
          f"{len(_TASTE['lb'])} dans tes écoutes", flush=True)


def taste_kind(artists):
    """'lb' = artiste dans tes écoutes ListenBrainz, 'lib' = seulement dans ta
    biblio, None sinon."""
    _refresh_taste()
    names = {_n(a) for a in re.split(r"\s*,\s*", artists or "") if a}
    if names & _TASTE["lb"]:
        return "lb"
    if names & _TASTE["lib"]:
        return "lib"
    return None


def taste_bonus(artists):
    """+0.05 si artiste dans tes écoutes ListenBrainz, +0.03 s'il est dans ta
    biblio, 0 sinon. Sert à départager, jamais à rendre « sûr »."""
    _refresh_taste()
    names = {_n(a) for a in re.split(r"\s*,\s*", artists or "") if a}
    if names & _TASTE["lb"]:
        return 0.05
    if names & _TASTE["lib"]:
        return 0.03
    return 0.0


# --- IDENTIFIER + VÉRIFIER -> métadonnées canoniques + confiance ------------
# Marqueurs de versions « ce n'est pas le morceau original » : karaoké,
# instrumental, piste sans voix… On les pénalise fortement pour qu'ils ne
# soient JAMAIS choisis en haute confiance — sauf si l'utilisateur les demande.
# (On NE touche pas à remix / slowed / nightcore / sped up : ça, c'est voulu.)
_JUNK_MARK = [
    "karaoke", "カラオケ", "가라오케", "노래방", "instrumental", "no guide",
    "guide melody", "originally performed", "backing track", "minus one",
    "sing along", "lyrics only", "off vocal", "bgm",
]


def _junk_penalty(seed, title, artist):
    """35 points de malus si le candidat est une version « pas l'original »
    (karaoké…) que l'amorce ne demandait pas ; 0 sinon."""
    blob = f"{title} {artist}".lower()
    s = (seed or "").lower()
    for w in _JUNK_MARK:
        if w in blob and w not in s:
            return 35
    return 0


def resolve_metadata(seed_artist, seed_title, direct=False, trusted=False):
    """Cœur du « born correct ». À partir d'une amorce (artiste?, titre), renvoie
    le meilleur candidat {title, artist, album, cover, conf, videoId, candidates}
    OU None. `conf` = 0..100. `candidates` = top 3 (le choisi en tête) pour
    pouvoir proposer d'autres versions à l'utilisateur."""
    seed_q = f"{seed_artist or ''} {seed_title or ''}".strip()
    if not seed_q:
        return None

    cands = []
    # 1a) Texte libre sans artiste explicite (« selfish girl ordinary kid »,
    #     extrait TikTok…) : recherche CROISÉE artiste + titre (smart_search).
    #     L'ancienne notation donnait 100 % à tout morceau dont le titre est
    #     contenu dans la requête -> le 1er résultat YT gagnait (Sophie Simmons).
    # Artiste connu (« Artiste - Titre », Shazam) : même recherche croisée,
    # avec le séparateur explicite -> l'artiste DOIT correspondre (l'ancienne
    # notation donnait 100 % à « Make You Feel My Love » pour « Irish Made Feel »).
    # Lien direct : on garde l'ancienne méthode (artiste = nom de la chaîne).
    yt = ytm()
    if yt is not None and not direct:
        sq = f"{seed_title} - {seed_artist}" if seed_artist and seed_title else seed_q
        try:
            best_t, alts_t, sure = smart_search.find_track(sq, n_alts=4)
            # Source fiable (Shazam) : un très bon score suffit, même si une
            # variante (« extended »…) le talonne.
            if trusted and best_t is not None and best_t.score >= 0.85:
                sure = True
        except Exception as e:
            print(f"[smart] échec ({e}) -> recherche simple", flush=True)
            best_t, alts_t, sure = None, [], False
        found = [t for t in ([best_t] + alts_t if best_t else []) if t.score >= 0.3]
        if not sure:
            # pas sûr : on départage par tes goûts (biblio / écoutes)
            for t in found:
                t.score = round(t.score + taste_bonus(t.artists), 3)
            found.sort(key=lambda t: t.score, reverse=True)
        for i, t in enumerate(found):
            conf = int(round(t.score * 100)) - _junk_penalty(seed_q, t.title, t.artists)
            if i == 0:
                # confiant -> au moins le seuil ; sinon plafonné sous le seuil
                # (même avec le bonus iTunes +8) -> quarantaine avec boutons.
                conf = max(conf, CONF_HIGH) if sure else min(conf, CONF_HIGH - 10)
            else:
                conf = min(conf, CONF_HIGH - 10)
            cands.append({"title": t.title, "artist": t.artists,
                          "album": t.album or None, "cover": t.cover or None,
                          "videoId": t.video_id, "conf": conf,
                          "sure": bool(sure and i == 0)})
        cands.sort(key=lambda c: c["conf"], reverse=True)
        cands = cands[:3]

    # 1b) YouTube Music : résultats structurés (artiste/titre/album/videoId)
    smart_ran = yt is not None and not direct
    if yt is not None and not cands and not smart_ran:
        try:
            results = yt.search(seed_q, filter="songs", limit=6)
        except Exception:
            results = []
        for r in results:
            if r.get("resultType") not in (None, "song", "video"):
                continue
            title = r.get("title") or ""
            if not title:
                continue
            artist = ", ".join(a["name"] for a in (r.get("artists") or [])
                               if a.get("name"))
            album = (r.get("album") or {}).get("name") \
                if isinstance(r.get("album"), dict) else None
            thumbs = r.get("thumbnails") or []
            score = (_match_score(seed_artist, seed_title, artist, title)
                     - _junk_penalty(seed_q, title, artist))
            cands.append({
                "title": title, "artist": artist, "album": album,
                "cover": thumbs[-1]["url"] if thumbs else None,
                "videoId": r.get("videoId"), "conf": score})
        cands.sort(key=lambda c: c["conf"], reverse=True)
        seen, uniq = set(), []
        for c in cands:                               # dédupe par videoId/titre
            k = c.get("videoId") or (c["artist"], c["title"])
            if k in seen:
                continue
            seen.add(k)
            uniq.append(c)
        cands = uniq[:3]

    best = cands[0] if cands else None

    # 2) iTunes / Deezer : confirme / complète album + pochette carrée (ou
    #    identifie si YouTube Music est absent).
    ext = itunes_lookup(seed_artist, seed_title) or deezer_lookup(seed_artist, seed_title)
    if best is None and ext:
        best = {"title": ext["title"], "artist": ext["artist"],
                "album": ext["album"], "cover": ext["cover"],
                "videoId": None, "conf": ext["score"]}
        cands = [best]
    elif best is not None and ext:
        if similarity(f"{best['artist']} {best['title']}",
                      f"{ext['artist']} {ext['title']}") >= 70:
            best["conf"] = min(100, best["conf"] + 8)
            if not best.get("album"):
                best["album"] = ext.get("album")
            if ext.get("cover"):
                best["cover"] = ext["cover"]          # pochette carrée > miniature

    if best is not None:
        best["candidates"] = cands or [best]
    return best


def yt_link(c):
    """Lien d'écoute pour vérifier un candidat (YouTube Music si on a l'ID,
    sinon une recherche YouTube)."""
    vid = c.get("videoId")
    if vid:
        return f"https://music.youtube.com/watch?v={vid}"
    q = urllib.parse.quote_plus(f"{c.get('artist') or ''} {c.get('title') or ''}".strip())
    return f"https://www.youtube.com/results?search_query={q}"


# --- Écriture des tags + pochette + nom canonique ---------------------------
def write_tags(path, title, artist, album):
    from mutagen import File as MutagenFile
    audio = MutagenFile(str(path), easy=True)
    if audio is None:
        return
    if audio.tags is None:
        try:
            audio.add_tags()
        except Exception:
            pass
    if title:
        audio["title"] = title
    if artist:
        audio["artist"] = artist
    if album:
        audio["album"] = album
    audio.save()


def embed_cover(path, url=None, data=None):
    """Intègre une pochette (octets JPEG `data`, ou téléchargée depuis `url`)."""
    if data is None:
        # Téléchargement seulement via cover_art.fetch (https + domaines
        # autorisés) : l'URL peut venir d'un utilisateur du site.
        if not url:
            return
        try:
            data = cover_art.fetch(url)
        except Exception:
            return
    try:
        from mutagen.mp3 import MP3
        from mutagen.id3 import ID3, APIC
        a = MP3(str(path), ID3=ID3)
        try:
            a.add_tags()
        except Exception:
            pass
        a.tags.delall("APIC")
        a.tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover",
                        data=data))
        a.save()
    except Exception:
        pass


def has_cover(path):
    try:
        from mutagen.id3 import ID3
        return bool(ID3(str(path)).getall("APIC"))
    except Exception:
        return False


def set_comment(path, text):
    try:
        from mutagen.id3 import ID3, COMM
        try:
            tags = ID3(str(path))
        except Exception:
            tags = ID3()
        tags.delall("COMM")
        tags.add(COMM(encoding=3, lang="fra", desc="", text=text))
        tags.save(str(path))
    except Exception as e:
        print(f"[lyra] commentaire non écrit : {e}", flush=True)


def find_cover(path, meta):
    """VRAIE pochette (carrée, ≥ 500 px) -> (jpeg, source) ou (None, None).
    Ordre (cover_art.best_cover) : pochette de l'identification, iTunes puis
    Deezer (vérifiés), album YouTube Music de la vidéo, miniature YT Music
    agrandie, image HD de la vidéo recadrée ; la miniature 480×360 n'est plus
    qu'un dernier recours."""
    artist, title = meta.get("artist"), meta.get("title")
    m = re.match(r"dl_([A-Za-z0-9_-]{11})$", Path(path).stem)
    vid = meta.get("videoId") or (m.group(1) if m else None)

    def _look(fn):
        def run():
            r = fn(artist, title) if artist and title else None
            return r.get("cover") if r else None
        return run

    return cover_art.best_cover(meta.get("cover"),
                                (_look(itunes_lookup), _look(deezer_lookup)),
                                vid=vid, ytm=ytm())


def finalize(path, meta, user):
    """Écrit les tags, la pochette et l'origine dans le fichier. Sans album connu,
    album = titre (convention des singles)."""
    if meta.get("artist"):                        # « Chaîne, Vrai artiste » -> vrai artiste
        meta["artist"] = title_tidy.clean_artist(meta["artist"])
    album = (meta.get("album") or "").strip() or (meta.get("title") or "").strip()
    write_tags(path, meta.get("title"), meta.get("artist"), album or None)
    try:
        data, src = find_cover(path, meta)
    except Exception as e:
        print(f"[lyra] pochette : {e}", flush=True)
        data, src = None, None
    if data:
        embed_cover(path, data=data)
        print(f"[lyra] pochette : {src}", flush=True)
    set_comment(path, tr("Ajouté avec Lyrathek par {user}", user=user))


def store(user, path, meta):
    """Range le fichier tagué et note l'ajout. Renvoie False si ce morceau était
    déjà dans la bibliothèque (rien n'est ajouté ni noté)."""
    dest, new = library.add(path, meta.get("artist"), meta.get("title"),
                            (meta.get("album") or "").strip() or None)
    if new:
        record_added(user, meta, library.relative(dest))
    return new


# --- Classifie une erreur en raison lisible ---------------------------------
def fail_reason(msg):
    m = (msg or "").lower()
    if ("403" in m or "not a bot" in m or "sign in" in m
            or "unable to download api page" in m):
        return tr("bloqué par YouTube (anti-bot)")
    if ("premiere" in m or "premieres in" in m or "will begin in" in m
            or "this live event" in m or "upcoming" in m):
        return tr("pas encore diffusé (Première YouTube)")
    if ("requested format" in m or "format is not available" in m
            or "page needs to be reloaded" in m):
        return tr("format indisponible")
    if ("aucun mp3" in m or "unavailable" in m or "not available" in m
            or "no video" in m or "private video" in m or "removed" in m):
        return tr("introuvable / indisponible")
    if "timed out" in m or "timeout" in m:
        return tr("trop long (timeout)")
    if "dossier de musique introuvable" in m:
        return tr("la musique est introuvable : disque ou NAS débranché ?")
    if "no space left" in m:
        return tr("plus de place sur le disque")
    if "permission denied" in m or "read-only file system" in m:
        return tr("le dossier de musique n'est pas modifiable")
    return (msg or tr("erreur inconnue")).strip().splitlines()[-1][:70]


# --- Historique des ajouts --------------------------------------------------
def _load_added():
    try:
        return json.loads(ADDED_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save_added(lst):
    try:
        ADDED_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = ADDED_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(lst[-ADDED_KEEP:], ensure_ascii=False, indent=1),
                       encoding="utf-8")
        tmp.replace(ADDED_FILE)
    except Exception as e:
        print(f"[lyra] historique non sauvé : {e}", flush=True)


def record_added(user, meta, path):
    """`path` : emplacement dans le dossier de musique."""
    lst = _load_added()
    lst.append({"id": secrets.token_hex(4), "ts": time.time(), "user": user,
                "artist": meta.get("artist") or "", "title": meta.get("title") or "",
                "path": path, "undone": False})
    _save_added(lst)


def _ago(ts):
    m = int((time.time() - ts) // 60)
    if m < 1:
        return tr("à l'instant")
    if m < 60:
        return tr("il y a {m} min", m=m)
    h = m // 60
    return tr("il y a {h} h", h=h) if h < 48 else tr("il y a {d} j", d=h // 24)


def do_undo(rid):
    """Retire un ajout de la bibliothèque (corbeille). Renvoie le message."""
    lst = _load_added()
    e = next((x for x in lst if x.get("id") == rid and not x.get("undone")), None)
    if not e:
        return tr("Déjà retiré ou inconnu.")
    try:
        path = library.find(e["artist"], e["title"], e.get("path"))
        if not path:
            return tr("❓ Fichier introuvable (déjà déplacé ou renommé ?). Rien n'a été retiré.")
        library.trash(path)
        e["undone"] = True
        _save_added(lst)
        return tr("🗑 Retiré : {artist} — {title}\nIl est dans la corbeille, récupérable.",
                  artist=e['artist'], title=e['title'])
    except Exception as ex:
        return tr("❌ Échec : {why}", why=fail_reason(str(ex)))


# --- Quarantaine (état persistant) ------------------------------------------
def _load_pending():
    try:
        return json.loads(PENDING_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_pending(d):
    try:
        PENDING_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = PENDING_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(PENDING_FILE)
    except Exception as e:
        print(f"[lyra] pending non sauvé : {e}", flush=True)


def purge_pending():
    """Supprime les quarantaines trop vieilles (fichier + entrée)."""
    d = _load_pending()
    now = time.time()
    changed = False
    for pid, info in list(d.items()):
        if now - info.get("ts", now) > config.PENDING_DAYS * 86400:
            try:
                if info.get("path"):
                    Path(info["path"]).unlink(missing_ok=True)
            except Exception:
                pass
            d.pop(pid, None)
            changed = True
    if changed:
        _save_pending(d)


_DIGITS = ["1️⃣", "2️⃣", "3️⃣"]


def _flat(c):
    """Candidat sans sa liste « candidates », qui le contient lui-même."""
    return {k: v for k, v in (c or {}).items() if k != "candidates"}


def quarantine(user, mp3, meta):
    """Déplace le mp3 en quarantaine locale et envoie la demande de validation,
    avec le LIEN du morceau choisi + une courte liste d'alternatives cliquables.
    Rien n'entre dans la biblio tant que l'utilisateur n'a pas tranché."""
    PENDING_DIR.mkdir(parents=True, exist_ok=True)
    pid = secrets.token_hex(4)
    dest = PENDING_DIR / f"{pid}.mp3"
    shutil.move(str(mp3), str(dest))

    cands = meta.get("candidates") or [meta]
    sel = cands[0]
    alts = cands[1:3]

    lines = [tr("⚠️ Pas totalement sûr (confiance {conf}%).", conf=meta.get('conf', 0)),
             "J'ai choisi :",
             f"🎵 {sel.get('artist') or '?'} — {sel.get('title') or '?'}",
             f"🔗 {yt_link(sel)}"]
    if alts:
        lines.append("")
        lines.append(tr("Autres possibilités :"))
        for i, c in enumerate(alts):
            lines.append(f"{_DIGITS[i]} {c.get('artist') or '?'} — "
                         f"{c.get('title') or '?'}")
            lines.append(f"      🔗 {yt_link(c)}")
    lines += ["", tr("• ✅ valider mon choix")]
    if alts:
        digits = " ".join(_DIGITS[:len(alts)])
        lines.append(tr("• {digits} prendre une autre version", digits=digits))
    lines += [tr("• ou écris le bon titre (ex. « Artiste - Titre »)"),
              tr("• 🗑 jeter")]
    buttons = [{"text": tr("✅ Valider"), "data": f"ok:{pid}"},
               {"text": tr("🗑 Jeter"), "data": f"no:{pid}"}]
    buttons += [{"text": _DIGITS[i], "data": f"pk:{pid}:{i + 1}"} for i in range(len(alts))]

    d = _load_pending()
    d[pid] = {"path": str(dest), "user": user, "meta": _flat(meta),
              "candidates": [_flat(c) for c in cands], "ts": time.time()}
    _save_pending(d)
    send(user, "\n".join(lines), buttons)


def ask_choice(user, meta):
    """Pas sûr ET rien de téléchargé : on propose les candidats en boutons et on
    ne télécharge QUE celui que l'utilisateur choisit (pas de double
    téléchargement, pas de fichier orphelin en quarantaine)."""
    cands = meta.get("candidates") or [meta]
    pid = secrets.token_hex(4)
    lines = [tr("🤔 Pas sûr (confiance {conf}%). C'est lequel ?", conf=meta.get('conf', 0)), ""]
    for i, c in enumerate(cands[:3]):
        kind = taste_kind(c.get("artist"))
        mark = {"lb": " ⭐", "lib": " 📚"}.get(kind, "")
        if already_owned(c.get("artist"), c.get("title")):
            mark += tr("  ✅ déjà dans Lyrathek")
        lines.append(f"{_DIGITS[i]} {c.get('artist') or '?'} — {c.get('title') or '?'}{mark}")
        lines.append(f"      🔗 {yt_link(c)}")
    lines += ["", tr("• touche le bon numéro"),
              tr("• ou écris « Artiste - Titre »"),
              tr("• 🗑 aucun"), tr("⭐ tu l'écoutes · 📚 artiste dans ta biblio · ✅ morceau "
                                   "déjà là")]
    buttons = [{"text": _DIGITS[i], "data": f"pk:{pid}:{i}"} for i in range(len(cands[:3]))]
    buttons.append({"text": tr("🗑 Aucun"), "data": f"no:{pid}"})
    d = _load_pending()
    d[pid] = {"path": None, "predl": True, "user": user, "meta": _flat(meta),
              "candidates": [_flat(c) for c in cands[:3]], "ts": time.time()}
    _save_pending(d)
    send(user, "\n".join(lines), buttons)


def _drop_pending(pid):
    """Oublie une demande en attente et efface son fichier. Renvoie sa fiche."""
    d = _load_pending()
    info = d.pop(pid, None)
    _save_pending(d)
    if info and info.get("path"):
        Path(info["path"]).unlink(missing_ok=True)
    return info


GONE = mark("⚠️ Ce morceau n'est plus en attente.")


def pick_pending(user, pid, idx):
    """La personne a choisi une version : on télécharge celle-là, on la tague et
    on la range (un fichier en attente est l'audio du 1er choix, pas de celui-ci)."""
    info = _load_pending().get(pid)
    cands = (info or {}).get("candidates") or []
    if not 0 <= idx < len(cands):
        send(user, tr(GONE))
        return
    c = cands[idx]
    own = already_owned(c.get("artist"), c.get("title"))
    if own:
        _drop_pending(pid)
        send(user, f"📚 {_owned_word(own)} : {own.get('artist')} — {own.get('title')}")
        return
    label = f"{c.get('artist') or ''} — {c.get('title') or ''}"
    pace.check(user)
    send(user, tr("⬇️ Je récupère : {label}…", label=label))
    try:
        new = fetch_candidate(user, c)
    except pace.Refused:
        raise
    except Exception as e:
        send(user, tr("❌ Échec : {why}", why=fail_reason(str(e))))
        return
    _drop_pending(pid)
    send(user, tr("✅ Rangé : {label}", label=label) if new else tr("📚 Déjà dans Lyrathek : {label}", label=label))


def fetch_candidate(user, c, local=None):
    """Télécharge un candidat connu (ou reprend son fichier `local`), le tague et
    le range. Renvoie False s'il était déjà dans la bibliothèque."""
    meta = {**_flat(c), "conf": 100}
    if local and Path(local).exists():
        finalize(Path(local), meta, user)
        return store(user, Path(local), meta)
    specs = [c["url"]] if c.get("url") else []          # vidéo d'une chaîne YouTube
    if c.get("videoId") and not c.get("url"):
        specs.append(f"https://music.youtube.com/watch?v={c['videoId']}")
    lab = f"{c.get('artist') or ''} {c.get('title') or ''}".strip()
    if lab:
        specs += [f"ytsearch1:{lab}", f"scsearch{SC_TRIES}:{lab}"]
    pace.take(user)
    with tempfile.TemporaryDirectory(dir=TMPDIR) as tmp:
        mp3 = download_audio(specs, tmp)
        finalize(mp3, meta, user)
        return store(user, mp3, meta)


def validate_pending(user, pid):
    """La personne valide un morceau en attente : on le range."""
    info = _load_pending().get(pid)
    if not info:
        send(user, tr(GONE))
        return
    if info.get("predl"):                  # rien de téléchargé : 1er candidat
        pick_pending(user, pid, 0)
        return
    path, meta = Path(info["path"]), info.get("meta") or {}
    if not path.exists():
        _drop_pending(pid)
        send(user, tr(GONE))
        return
    label = f"{meta.get('artist') or ''} — {meta.get('title') or ''}"
    try:
        new = store(user, path, meta)
    except Exception as e:                 # le fichier reste en attente
        send(user, tr("❌ Échec du rangement : {why}", why=fail_reason(str(e))))
        return
    _drop_pending(pid)
    send(user, tr("✅ Validé et rangé : {label}", label=label) if new else tr("📚 Déjà dans Lyrathek : {label}",
                                                                 label=label))


def forget_user(user):
    """Compte supprimé : ses choix en attente partent, ses ajouts restent sans nom."""
    for pid, info in list(_load_pending().items()):
        if info.get("user") == user:
            _drop_pending(pid)
    added = _load_added()
    for e in added:
        if e.get("user") == user:
            e["user"] = None
    _save_added(added)


def discard_pending(user, pid):
    if _drop_pending(pid):
        send(user, tr("🗑 Abandonné."))


def correct_pending(user, pid, new_text):
    """La personne a donné le bon titre : on ré-identifie et on range. Renvoie
    False si le morceau n'est plus en attente."""
    d = _load_pending()
    info = d.get(pid)
    if not info:
        return False
    s_art, s_tit = _split_artist_title(new_text)
    if info.get("predl"):
        pace.check(user)
        _drop_pending(pid)
        process_track(user, s_art, s_tit)
        return True
    path = Path(info["path"])
    if not path.exists():
        _drop_pending(pid)
        return False
    send(user, tr("🔎 Je corrige avec ton titre…"))
    meta = resolve_metadata(s_art, s_tit)
    if not meta or not (meta.get("title") or "").strip():
        # pas de correspondance : on écrit au moins ce que la personne a dit
        meta = {"title": (s_tit or new_text).strip(), "artist": (s_art or "").strip(),
                "album": None, "cover": None, "conf": 100, "videoId": None}
    finalize(path, meta, user)
    d[pid]["meta"] = _flat(meta)
    _save_pending(d)
    validate_pending(user, pid)            # correction explicite : on fait confiance
    return True


# --- Spotify (lien -> liste de titres -> pipeline unitaire) -----------------
SPOTIFY_RE = re.compile(r"(?:open\.spotify\.com/|spotify:)(?:intl-[a-z]+/)?"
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


def _find_key(obj, key):
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            r = _find_key(v, key)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = _find_key(v, key)
            if r is not None:
                return r
    return None


def spotify_resolve(kind, sid):
    data = _spotify_embed(kind, sid)
    entity = _find_key(data, "entity") or {}
    name = entity.get("title") or entity.get("name") or "?"
    label = {"track": f"« {name} »", "album": tr("Album « {name} »", name=name),
             "playlist": f"Playlist « {name} »"}.get(kind, f"« {name} »")
    tracks = []
    tl = _find_key(data, "trackList")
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


def handle_spotify(user, kind, sid):
    try:
        label, tracks = spotify_resolve(kind, sid)
    except Exception as e:
        send(user, tr("❌ Spotify : {why}", why=str(e)[:200]))
        return
    if not tracks:
        send(user, tr("❌ Spotify : aucun titre trouvé."))
        return
    total = len(tracks)
    if total > SPOTIFY_MAX:
        send(user, tr("🎧 {label} — {total} titres, je prends les {spotify_max} premiers "
                      "(plafond).",
                      label=label, total=total, spotify_max=SPOTIFY_MAX))
        tracks = tracks[:SPOTIFY_MAX]
    else:
        send(user, tr("🎧 {label} — {total} titre(s). Traitement…", label=label, total=total))

    ok = quarantined = owned = 0
    fails = []
    t0 = time.time()
    for i, (artist, title) in enumerate(tracks, 1):
        pace.between()
        try:
            status = process_track(user, artist, title, announce=False)
            if status == "ok":
                ok += 1
            elif status == "quarantine":
                quarantined += 1
            elif status == "owned":
                owned += 1
        except pace.Refused:
            raise
        except Exception as e:
            fails.append((artist, title, fail_reason(str(e))))
            print(f"[spotify] échec « {artist} - {title} » : {e}", flush=True)
        if len(tracks) > 1 and (i % 10 == 0 or i == len(tracks)):
            send(user, tr("… {i}/{n}  ·  ✅ {ok}  ·  📚 {owned}  ·  ⚠️ {quarantined} à "
                          "valider  ·  ❌ {n2}",
                          i=i, n=len(tracks), ok=ok, owned=owned, quarantined=quarantined, n2=len(fails)))

    mins, secs = divmod(int(time.time() - t0), 60)
    lines = [tr("✅ {label} : {ok} rangé(s), {owned} déjà dans Lyrathek, {quarantined} en "
                "attente de validation  (en {mins}m{secs}).",
                label=label, ok=ok, owned=owned, quarantined=quarantined, mins=mins, secs=f"{secs:02d}")]
    if fails:
        lines.append("")
        lines.append(tr("❌ {n} échec(s) :", n=len(fails)))
        for artist, title, reason in fails[:15]:
            who = f"{artist} – {title}" if artist else title
            lines.append(f"• {who} — {reason}")
        if len(fails) > 15:
            lines.append(tr("… + {more} autre(s)", more=len(fails) - 15))
    send(user, "\n".join(lines))


# --- Amorce : d'un message vers (artiste?, titre?, specs de téléchargement) --
_LBL_TITLE = re.compile(
    r"(?:titre|title|chanson|musique|song|track)\s*[:=]\s*(.+?)"
    r"(?=\s+(?:artiste|artist|par|by)\s*[:=]|$)", re.I)
_LBL_ARTIST = re.compile(
    r"(?:artiste|artist|par|by)\s*[:=]\s*(.+?)"
    r"(?=\s+(?:titre|title|chanson|musique|song|track)\s*[:=]|$)", re.I)


def _split_artist_title(text):
    """Analyse une demande texte -> (artiste, titre). Comprend :
      - « titre: X artiste: Y » / « artiste: Y titre: X » (étiquettes, 2 ordres)
      - « Artiste - Titre »
      - un simple titre -> (None, titre)."""
    t = (text or "").strip()
    mt, ma = _LBL_TITLE.search(t), _LBL_ARTIST.search(t)
    if mt or ma:
        title = mt.group(1).strip() if mt else ""
        artist = ma.group(1).strip() if ma else ""
        return (artist or None), (title or None)
    parts = re.split(r"\s[-–—]\s", t, maxsplit=1)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        return parts[0].strip(), parts[1].strip()
    return None, t or None


class ShortMusicUnknown(Exception):
    pass


def seed_from_spec(spec, reply):
    """Renvoie (seed_artist, seed_title, download_specs, is_clip, trusted).
    trusted = infos Shazam (dict) quand le morceau a été reconnu à l'oreille.
    download_specs = liste de sources à tenter (URL directe et/ou recherches).
    Lève ShortMusicUnknown si un extrait est inidentifiable."""
    urls = URL_RE.findall(spec)
    if not urls:                                   # texte libre
        art, tit = _split_artist_title(spec)
        return art, tit, None, False, None         # specs décidés après résolution

    url = urls[0]
    host = urllib.parse.urlparse(url).netloc.lower().replace("www.", "")

    # Lien Shazam (partage depuis l'appli) -> on lit le morceau, puis recherche
    m_sz = re.search(r"shazam\.com/(?:[a-z]{2}(?:-[a-z]{2})?/)?(?:track|song)/(\d+)",
                     url, re.I)
    if m_sz:
        info = shazam_id.track_info(m_sz.group(1)) if shazam_ok() else None
        if not info:
            raise RuntimeError(tr("lien Shazam illisible — envoie plutôt le titre"))
        reply(tr("🎯 Shazam : {artist} — {title}", artist=info['artist'], title=info['title']))
        return info["artist"] or None, info["title"], None, False, info
    path = urllib.parse.urlparse(url).path.lower()
    is_yt_short = "/shorts/" in path
    is_clip = any(host.endswith(d) for d in CLIP)

    if "tiktok.com" in host:
        # Post Photo (diaporama) : yt-dlp refuse /photo/, mais l'adresse en
        # /video/ lui fait récupérer la musique (et souvent son titre).
        real = resolve_url(url)
        if "/photo/" in real:
            url = real.replace("/photo/", "/video/")
            print(f"[tiktok] post Photo -> {url}", flush=True)

    if is_clip or is_yt_short:
        # 1) on ÉCOUTE le son (Shazam) : plus fiable que la légende / « son
        #    original ». 2) sinon, métadonnées de la plateforme comme avant.
        if config.SHAZAM_FIRST and shazam_ok():
            pace.allowed()
            reply(tr("🎧 J'écoute le son…"))
            hit = None
            try:
                with tempfile.TemporaryDirectory(dir=TMPDIR) as tmp:
                    hit = shazam_id.recognize_file(_ytdlp_once(url, tmp))
            except Exception as e:
                print(f"[shazam] clip : {e}", flush=True)
            if hit and hit.get("sure") is False:
                hit = None                       # pas sûr : on lit la page
            if hit:
                reply(tr("🎯 Reconnu : {artist} — {title}{note}",
                         artist=hit['artist'], title=hit['title'], note=_speed_note(hit)))
                return hit["artist"] or None, hit["title"], None, True, hit
        # Post Photo / diaporama, ou Shazam sans réponse : la page TikTok.
        if "tiktok.com" in host:
            got = tiktok_fallback(url, reply)
            if got:
                return got[0], got[1], None, True, {"artist": got[0], "title": got[1]}
        reply("🔎 Identification du son…")
        q = clip_to_query(url)
        if not q and is_yt_short:
            raw, _up = media_meta(url)
            if raw and "#" not in raw:
                q = _clean_seed(raw)
        if not q:
            raise ShortMusicUnknown()
        art, tit = _split_artist_title(q)
        return art, tit, None, True, None

    # Lien direct (YouTube / YT Music / SoundCloud / Bandcamp) : on lit son
    # titre/chaîne pour amorcer, et on garde l'URL comme source de secours.
    title, uploader = media_meta(url)
    art, tit = tidy_direct_seed(uploader, title) if title else (None, None)
    # Vidéo publiée par la chaîne de l'artiste, « ARTISTE | Titre » : on connaît
    # déjà artiste ET titre -> pas besoin d'un sosie trouvé par la recherche.
    sure = {"artist": art, "title": tit, "direct": True} \
        if (title and art and tit and title_tidy.from_channel()) else None
    return art, tit, [url], False, sure


# --- Pipeline unitaire : identifie, télécharge, tague, route ----------------
def process_track(user, seed_artist, seed_title, download_specs=None,
                  announce=True, trusted=None):
    """Traite UN morceau de bout en bout. Renvoie 'ok' | 'quarantine' | 'owned'.
    Lève une exception en cas d'échec de téléchargement."""
    # Lien direct (YouTube/SC/Bandcamp envoyé par l'utilisateur) vs recherche
    # (texte / extrait). Pour un lien direct, on télécharge CE que l'user a
    # envoyé — la résolution ne sert qu'aux tags.
    is_direct = bool(download_specs)

    # 1) identifier + vérifier (pour les tags, et pour un éventuel videoId en
    #    mode recherche)
    meta = resolve_metadata(seed_artist, seed_title, direct=is_direct,
                            trusted=bool(trusted))

    # Shazam a identifié le morceau mais YouTube Music ne le trouve pas (ou
    # pas sûrement) : on garde les infos Shazam (fiables) et on cherche
    # l'audio sur YouTube / SoundCloud au lieu de proposer des sosies.
    # « Artiste - Titre » tapé à la main et rien de proche sur YT Music : on
    # fait confiance à ce que l'utilisateur a écrit.
    if (not trusted and not is_direct and seed_artist and seed_title
            and (meta is None or meta.get("conf", 0) < 40)):
        trusted = {"artist": seed_artist, "title": seed_title}
    if trusted and not is_direct:
        # … ET le titre trouvé doit être celui de Shazam : même artiste ne
        # suffit pas (« Bad Boy (Hardtekk) » de KR4XX -> « ARBEITSLOS -
        # Hardtekk » du même KR4XX, puis « déjà dans Lyrathek » à tort)
        ok_meta = (meta is not None and meta.get("conf", 0) >= CONF_HIGH
                   and meta.get("sure")
                   and similarity(meta.get("title"), trusted.get("title")) >= TITLE_FLOOR)
        if not ok_meta:
            print(f"[shazam] pas trouvé sur YT Music -> recherche YouTube avec "
                  f"les infos Shazam ({trusted.get('artist')} — "
                  f"{trusted.get('title')})", flush=True)
            meta = {"title": trusted.get("title"), "artist": trusted.get("artist"),
                    "album": trusted.get("album"), "cover": trusted.get("cover"),
                    "videoId": None, "conf": max(CONF_HIGH, 90), "sure": True}
            meta["candidates"] = [dict(meta)]

    # Lien direct : on ne garde les tags « propres » trouvés par la recherche
    # QUE si l'artiste identifié est bien nommé dans le titre ou la chaîne de la
    # vidéo. Sinon la recherche a trouvé un SOSIE (même titre, autre artiste) :
    # on jette ces tags, on gardera le titre de la vidéo, et quarantaine.
    if is_direct and meta:
        hay = f"{seed_title or ''} {seed_artist or ''}".lower()
        art = (meta.get("artist") or "").lower()
        first_art = re.split(r"\s*(?:,|&|/|feat\.?|ft\.?| x )\s*", art)[0].strip()
        if not first_art or first_art not in hay:
            meta = None
        elif seed_title and similarity(meta.get("title"), seed_title) < TITLE_FLOOR:
            meta = None                          # bon artiste, autre morceau : sosie
    # Artiste + titre lus dans la vidéo de la chaîne de l'artiste : fiables.
    if is_direct and meta is None and trusted and trusted.get("direct"):
        meta = {"title": trusted["title"], "artist": trusted["artist"], "album": None,
                "cover": None, "videoId": None, "conf": CONF_HIGH, "sure": True}

    # 2) sources de téléchargement
    specs = []
    if is_direct:
        specs += list(download_specs)                 # la vidéo envoyée, d'abord
    elif meta and meta.get("videoId"):
        specs.append(f"https://music.youtube.com/watch?v={meta['videoId']}")
    label = (f"{meta['artist']} {meta['title']}" if meta
             else f"{seed_artist or ''} {seed_title or ''}").strip()
    if label:
        specs.append(f"ytsearch1:{label}")
        specs.append(f"scsearch{SC_TRIES}:{label}")
    if not specs:
        raise RuntimeError(tr("rien à télécharger"))

    # Mode recherche (texte / extrait / Spotify) : si on n'est pas sûr, on
    # demande AVANT de télécharger. (Lien direct : on télécharge ce que
    # l'utilisateur a envoyé, puis quarantaine si besoin, comme avant.)
    if not is_direct and meta is not None:
        pre_t = similarity(meta.get("title"), seed_title or meta.get("title"))
        pre_ok = pre_t >= TITLE_FLOOR or bool(meta.get("sure"))
        if not (meta.get("conf", 0) >= CONF_HIGH and pre_ok):
            ask_choice(user, meta)
            return "quarantine"

    # Déjà dans la biblio ? (identification fiable seulement)
    if meta is not None:
        own = already_owned(meta.get("artist"), meta.get("title"))
        if own:
            if announce:
                send(user, f"📚 {_owned_word(own)} : {own.get('artist')} — "
                              f"{own.get('title')}")
            return "owned"

    pace.take(user)
    if announce:
        send(user, tr("⬇️ Téléchargement de « {label} »…", label=label))

    with tempfile.TemporaryDirectory(dir=TMPDIR) as tmp:
        mp3 = download_audio(specs, tmp)

        # 3) métadonnées finales : la résolution si on en a une, sinon l'amorce
        if meta:
            final = dict(meta)
        else:
            final = {"title": seed_title or label, "artist": seed_artist or "",
                     "album": None, "cover": None, "conf": 0}

        # 4) confiance -> routage
        conf = final.get("conf", 0)
        tsim = similarity(final.get("title"), seed_title or final.get("title"))
        # smart_search a déjà croisé titre + artiste : la requête contient aussi
        # l'artiste, donc tsim (titre seul vs requête entière) serait trop bas.
        title_ok = tsim >= TITLE_FLOOR or bool(final.get("sure"))
        high = (meta is not None and conf >= CONF_HIGH and title_ok)

        finalize(mp3, final, user)
        label = f"{final.get('artist') or ''} — {final.get('title') or ''}"
        if not high:                       # pas sûr : la personne tranche
            quarantine(user, mp3, final)
            return "quarantine"
        if not store(user, mp3, final):
            if announce:
                send(user, tr("📚 Déjà dans Lyrathek : {label}", label=label))
            return "owned"
        if announce:
            send(user, tr("✅ Ajouté : {label}\n🔗 {link}\nIl arrive dans l'application d'ici "
                          "quelques minutes.",
                          label=label, link=yt_link(final)))
        return "ok"


def unsure_msg(hit):
    """Résultat pas sûr (son très bruité) : on propose, on ne télécharge pas."""
    return (tr("🤔 Pas sûr : j'ai peut-être entendu « {artist} — {title} », mais le son est "
               "trop faible ou trop bruité pour en être certain.\nSi c'est bien ça, tape ce "
               "titre. Sinon, réessaie plus près de la source (téléphone près de "
               "l'enceinte), pendant le refrain.",
               artist=hit['artist'], title=hit['title']))


def _speed_note(hit):
    if (hit or {}).get("clean") == "voix retirée":
        return tr(" (voix par-dessus : reconnu après avoir retiré la voix)")
    if (hit or {}).get("clean"):
        return tr(" (son bruité : reconnu après nettoyage)")
    f = (hit or {}).get("speed")
    if not f:
        return ""
    return (tr(" (l'extrait était accéléré, je prends l'original)") if f > 1
            else tr(" (l'extrait était ralenti, je prends l'original)"))
