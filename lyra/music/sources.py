"""D'un message (texte ou lien) à ce qu'il faut chercher : artiste, titre, adresses à télécharger."""
import json
import re
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

from .. import config
from ..i18n import tr
from . import clips, deezer, download, pace, pending, shazam_id, title_tidy, versions, webpage

CLIP = ("tiktok.com", "instagram.com", "x.com", "twitter.com",
        "facebook.com", "fb.watch")
URL_RE = re.compile(r"https?://[^\s]+")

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
    l'oEmbed YouTube pour avoir au moins le titre de la vidéo. Lève une exception
    si le lien est celui d'un album ou d'une playlist."""
    title = uploader = None
    songs = []
    try:
        p = download.run([config.YTDLP, "--skip-download", "-J", *download.ytdlp_common(),
                          "--no-playlist", "--playlist-items", "1:2", url], timeout=90)
        if p.returncode == 0 and p.stdout.strip():
            d = json.loads(p.stdout)
            songs = [e for e in d.get("entries") or [] if e]
            d = songs[0] if songs else d
            title = (d.get("track") or d.get("title") or "").strip() or None
            uploader = (d.get("artist") or d.get("uploader")
                        or d.get("channel") or "").strip() or None
    except Exception:
        pass
    if len(songs) > 1:
        raise RuntimeError(tr("ce lien contient plusieurs morceaux : envoie-les un par un"))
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


# --- Amorce : d'un message vers (artiste?, titre?, specs de téléchargement) --
_LBL_TITLE = re.compile(
    r"\b(?:titre|title|chanson|musique|song|track)\s*[:=]\s*(.+?)"
    r"(?=\s+(?:artiste|artist|par|by)\s*[:=]|$)", re.I)
_LBL_ARTIST = re.compile(
    r"\b(?:artiste|artist|par|by)\s*[:=]\s*(.+?)"
    r"(?=\s+(?:titre|title|chanson|musique|song|track)\s*[:=]|$)", re.I)


def split_artist_title(text):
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


def from_file_name(stem):
    """« 03 - Zaz_-_Je veux » -> (artiste ou None, titre)."""
    return split_artist_title(re.sub(r"^\d{1,3}(?:\s*[.)\-_]\s*|\s+)(?=\D)", "", stem).replace("_", " "))


def _on(host, *sites):
    """L'adresse est-elle sur un de ces sites ? « netflix.com » n'est pas « x.com »."""
    return any(host == s or host.endswith("." + s) for s in sites)


class ShortMusicUnknown(Exception):
    """Musique de l'extrait non trouvée. `sound` : son fichier, gardé pour le comparer quand la
    personne donnera un indice (ou None) ; `close` : les versions les plus proches."""
    def __init__(self, sound=None, close=()):
        super().__init__("musique inconnue")
        self.sound, self.close = sound, list(close)


def _clip_seed(url, host, tmp, reply):
    """La musique d'un extrait. On ÉCOUTE d'abord (Shazam) : plus fiable que la légende. Puis on
    cherche la version exacte, et en dernier on se fie à ce que dit la page."""
    sound = hit = page = None
    if config.SHAZAM_FIRST:
        pace.allowed()
        reply(tr("🎧 J'écoute le son…"))
        try:
            sound = download.ytdlp_once(url, tmp)
            hit = shazam_id.recognize_file(sound)
        except Exception as e:
            print(f"[shazam] clip : {e}", flush=True)
    # Post Photo / diaporama, ou Shazam sans réponse : la page TikTok.
    if _on(host, "tiktok.com") and not (hit and hit.get("sure")):
        page = clips.tiktok_page_music(url)
        got, heard = clips.tiktok_fallback(page, reply, tmp)
        if got and not heard:
            return got["artist"], got["title"], None, True, got
        hit = got or hit
        clean = Path(tmp) / "son.mp3"            # le son du post, sans la voix de la vidéo
        sound = clean if clean.exists() and clean.stat().st_size else sound
    sure = bool(hit and hit.get("sure"))
    if sure and not hit.get("speed"):
        reply(heard_msg(hit))
        return hit["artist"] or None, hit["title"], None, True, hit

    info = {} if sure else clips.clip_info(url)
    searches = versions.around(hit["artist"], hit["title"], hit.get("speed")) if hit else []
    if not sure:
        searches += clips.clip_searches(info, page)
    found = versions.Found()
    if sound and searches and config.COMPARE:
        reply(tr("🔎 Je compare le son avec les versions de YouTube et SoundCloud…"))
        found = versions.find(sound, searches)
    if found.same:
        reply(same_msg(found.same))
        return found.same["artist"], found.same["title"], None, True, {**found.same, "exact": True}
    if sure:
        reply(heard_msg(hit))
        return hit["artist"] or None, hit["title"], None, True, hit
    q = clips.clip_to_query(info)
    if not q and "/shorts/" in url:
        raw, _up = media_meta(url)
        if raw and "#" not in raw:
            q = _clean_seed(raw)
    if not q:
        raise ShortMusicUnknown(pending.keep_sound(sound) if sound else None, found.close)
    art, tit = split_artist_title(q)
    return art, tit, None, True, None


def heard_msg(hit):
    return tr("🎯 Reconnu : {artist} — {title}{note}",
              artist=hit['artist'], title=hit['title'], note=shazam_id.speed_note(hit))


def same_msg(c):
    return tr("🎯 Même son trouvé : {artist} — {title}", artist=c["artist"], title=c["title"])


def seed_from_spec(spec, reply):
    """Renvoie (seed_artist, seed_title, download_specs, is_clip, trusted).
    trusted = infos Shazam (dict) quand le morceau a été reconnu à l'oreille.
    download_specs = liste de sources à tenter (URL directe et/ou recherches).
    Lève ShortMusicUnknown si un extrait est inidentifiable."""
    urls = URL_RE.findall(spec)
    if not urls:                                   # texte libre
        art, tit = split_artist_title(spec)
        return art, tit, None, False, None         # specs décidés après résolution

    url = urls[0]
    webpage.check_public(url)
    host = (urllib.parse.urlsplit(url).hostname or "").lower()

    # Lien Shazam (partage depuis l'appli) -> on lit le morceau, puis recherche
    m_sz = re.search(r"shazam\.com/(?:[a-z]{2}(?:-[a-z]{2})?/)?(?:track|song)/(\d+)",
                     url, re.I)
    if m_sz:
        info = shazam_id.track_info(m_sz.group(1)) if shazam_id.available() else None
        if not info:
            raise RuntimeError(tr("lien Shazam illisible — envoie plutôt le titre"))
        reply(tr("🎯 Shazam : {artist} — {title}", artist=info['artist'], title=info['title']))
        return info["artist"] or None, info["title"], None, False, info
    m_dz = deezer.TRACK_RE.search(url)
    if m_dz:
        info = deezer.track(m_dz[1])
        return info["artist"] or None, info["title"], None, False, info
    path = urllib.parse.urlparse(url).path.lower()
    is_yt_short = "/shorts/" in path
    is_clip = _on(host, *CLIP)

    if _on(host, "tiktok.com"):
        # Post Photo (diaporama) : yt-dlp refuse /photo/, mais l'adresse en
        # /video/ lui fait récupérer la musique (et souvent son titre).
        real = clips.resolve_url(url)
        if "/photo/" in real:
            url = real.replace("/photo/", "/video/")
            print(f"[tiktok] post Photo -> {url}", flush=True)

    if is_clip or is_yt_short:
        with tempfile.TemporaryDirectory(dir=config.TMP_DIR) as tmp:
            return _clip_seed(url, host, tmp, reply)

    # Lien direct (YouTube / YT Music / SoundCloud / Bandcamp) : on lit son
    # titre/chaîne pour amorcer, et on garde l'URL comme source de secours.
    title, uploader = media_meta(url)
    art, tit = tidy_direct_seed(uploader, title) if title else (None, None)
    # Vidéo publiée par la chaîne de l'artiste, « ARTISTE | Titre » : on connaît
    # déjà artiste ET titre -> pas besoin d'un sosie trouvé par la recherche.
    sure = {"artist": art, "title": tit, "direct": True} \
        if (title and art and tit and title_tidy.from_channel()) else None
    return art, tit, [url], False, sure
