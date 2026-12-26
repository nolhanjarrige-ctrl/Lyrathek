"""D'un message (texte ou lien) à ce qu'il faut chercher : artiste, titre, adresses à télécharger."""
import json
import re
import tempfile
import urllib.parse
import urllib.request

from .. import config
from ..i18n import tr
from . import clips, deezer, download, pace, shazam_id, title_tidy, webpage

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


def _on(host, *sites):
    """L'adresse est-elle sur un de ces sites ? « netflix.com » n'est pas « x.com »."""
    return any(host == s or host.endswith("." + s) for s in sites)


class ShortMusicUnknown(Exception):
    pass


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
        # 1) on ÉCOUTE le son (Shazam) : plus fiable que la légende / « son
        #    original ». 2) sinon, métadonnées de la plateforme comme avant.
        if config.SHAZAM_FIRST and shazam_id.available():
            pace.allowed()
            reply(tr("🎧 J'écoute le son…"))
            hit = None
            try:
                with tempfile.TemporaryDirectory(dir=config.TMP_DIR) as tmp:
                    hit = shazam_id.recognize_file(download.ytdlp_once(url, tmp))
            except Exception as e:
                print(f"[shazam] clip : {e}", flush=True)
            if hit and hit.get("sure") is False:
                hit = None                       # pas sûr : on lit la page
            if hit:
                reply(tr("🎯 Reconnu : {artist} — {title}{note}",
                         artist=hit['artist'], title=hit['title'], note=shazam_id.speed_note(hit)))
                return hit["artist"] or None, hit["title"], None, True, hit
        # Post Photo / diaporama, ou Shazam sans réponse : la page TikTok.
        if _on(host, "tiktok.com"):
            got = clips.tiktok_fallback(url, reply)
            if got:
                return got[0], got[1], None, True, {"artist": got[0], "title": got[1]}
        reply("🔎 Identification du son…")
        q = clips.clip_to_query(url)
        if not q and is_yt_short:
            raw, _up = media_meta(url)
            if raw and "#" not in raw:
                q = _clean_seed(raw)
        if not q:
            raise ShortMusicUnknown()
        art, tit = split_artist_title(q)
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
