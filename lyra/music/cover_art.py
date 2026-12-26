"""
Choisir une VRAIE pochette (bibliothèque standard + ffmpeg).

Règle : une pochette est « bonne » si elle est à peu près carrée et fait au
moins MIN_PX de côté. Les miniatures de vidéo YouTube (480×360, bandes noires)
ne servent plus qu'en tout dernier recours, recadrées en carré.

Ordre de recherche (best_cover) :
  1. URL déjà trouvée par l'identification (iTunes 600 / Deezer 1000 / YT Music)
  2. recherches vérifiées fournies par l'appelant (iTunes puis Deezer)
  3. pochette de l'ALBUM YouTube Music lié à la vidéo (videoId)
  4. miniature YouTube Music agrandie (lh3.googleusercontent… =w1200-h1200)
  5. image de la vidéo en haute définition, recadrée en carré (ffmpeg)
  6. hqdefault (480×360) tel quel — comme avant, mieux que rien
"""
import re
import struct
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .. import __version__

MIN_PX = 500
UA = f"Lyrathek/{__version__} (self-hosted music library)"
_GOOG = re.compile(r"=w\d+-h\d+[^/]*$")
_YTIMG = re.compile(r"i\.ytimg\.com/vi(?:_webp)?/([A-Za-z0-9_-]{11})/")


# Domaines d'où une pochette peut être téléchargée (https uniquement). Une URL
# de pochette peut venir d'un utilisateur du site (/api/pick) : sans cette
# liste, le serveur irait chercher n'importe quelle adresse (réseau local
# file://…). Un hôte est accepté s'il EST le domaine ou s'il
# en est un sous-domaine (lh3.googleusercontent.com -> googleusercontent.com).
COVER_DOMAINS = (
    "ytimg.com",                # miniatures YouTube (i.ytimg.com)
    "googleusercontent.com",    # YouTube Music (lh3., yt3.)
    "ggpht.com",                # YouTube Music (yt3.ggpht.com)
    "mzstatic.com",             # iTunes / Apple Music / Shazam
    "shazam.com",               # Shazam (images.shazam.com)
    "dzcdn.net",                # Deezer (cdn-images., e-cdns-images.)
    "scdn.co",                  # Spotify (i.scdn.co)
    "sndcdn.com",               # SoundCloud (i1.sndcdn.com)
)
MAX_BYTES = 15 * 1024 * 1024    # une pochette ne fait jamais 15 Mo


def cover_domain(url):
    """Domaine autorisé dont relève `url`, ou None (pas https, port exotique,
    hôte hors liste)."""
    try:
        u = urllib.parse.urlsplit(url or "")
        port = u.port
    except ValueError:
        return None
    host = (u.hostname or "").rstrip(".").lower()
    if u.scheme != "https" or not host or port not in (None, 443):
        return None
    for d in COVER_DOMAINS:
        if host == d or host.endswith("." + d):
            return d
    return None


class _SameDomainRedirect(urllib.request.HTTPRedirectHandler):
    """Suit une redirection seulement si elle reste en https sur le MÊME
    domaine autorisé (lh3 -> lh4.googleusercontent.com : oui ; ytimg ->
    autre domaine, même autorisé : non)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        newurl = urllib.parse.urljoin(req.full_url, newurl)
        here = cover_domain(req.full_url)
        if not here or cover_domain(newurl) != here:
            raise urllib.error.HTTPError(newurl, code,
                                         "redirection de pochette refusée",
                                         headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_SameDomainRedirect)


def fetch(url, timeout=15):
    """Télécharge une image depuis un domaine autorisé (ValueError sinon)."""
    if not cover_domain(url):
        raise ValueError(f"adresse de pochette refusée : {str(url)[:80]}")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with _OPENER.open(req, timeout=timeout) as r:
        data = r.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("pochette trop lourde")
    return data


def img_size(data):
    """(largeur, hauteur) d'un JPEG / PNG / WebP, (0, 0) si illisible."""
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", data[16:24])
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            if data[12:16] == b"VP8X":
                return (int.from_bytes(data[24:27], "little") + 1,
                        int.from_bytes(data[27:30], "little") + 1)
            if data[12:16] == b"VP8 ":
                w, h = struct.unpack("<HH", data[26:30])
                return w & 0x3FFF, h & 0x3FFF
            return 0, 0
        if data[:2] == b"\xff\xd8":
            i = 2
            while i < len(data) - 9:
                if data[i] != 0xFF:
                    i += 1
                    continue
                m = data[i + 1]
                if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                         0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return w, h
                if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
                    i += 2
                    continue
                i += 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
    except Exception:
        pass
    return 0, 0


def is_jpeg(data):
    return data[:2] == b"\xff\xd8"


def good(data, min_px=MIN_PX):
    """Carrée (± 10 %) et assez grande."""
    w, h = img_size(data or b"")
    return bool(w and h and min(w, h) >= min_px and max(w, h) <= min(w, h) * 1.1)


def upscale(url):
    """Miniature YouTube Music (lh3/yt3 « =w120-h120… ») -> version 1200 px."""
    if url and ("googleusercontent.com" in url or "ggpht.com" in url) and _GOOG.search(url):
        return _GOOG.sub("=w1200-h1200-l90-rj", url)
    return url


def to_jpeg_square(data):
    """Recadre au centre en carré et réencode en JPEG (ffmpeg). None si échec."""
    with tempfile.TemporaryDirectory() as d:
        src, dst = Path(d) / "in", Path(d) / "out.jpg"
        src.write_bytes(data)
        try:
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(src),
                            "-vf", "crop='min(iw,ih)':'min(iw,ih)'", "-q:v", "2",
                            "-frames:v", "1", str(dst)],
                           check=True, timeout=30, capture_output=True)
            out = dst.read_bytes()
            return out if is_jpeg(out) else None
        except Exception:
            return None


def as_jpeg(data):
    """Les lecteurs (APIC image/jpeg) attendent du JPEG : convertit sinon."""
    if is_jpeg(data):
        return data
    with tempfile.TemporaryDirectory() as d:
        src, dst = Path(d) / "in", Path(d) / "out.jpg"
        src.write_bytes(data)
        try:
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(src),
                            "-q:v", "2", "-frames:v", "1", str(dst)],
                           check=True, timeout=30, capture_output=True)
            out = dst.read_bytes()
            return out if is_jpeg(out) else None
        except Exception:
            return None


def try_url(url, min_px=MIN_PX):
    """Télécharge `url` (agrandie si possible) ; renvoie le JPEG s'il est bon."""
    if not url:
        return None
    for u in dict.fromkeys([upscale(url), url]):
        try:
            data = fetch(u)
        except Exception:
            continue
        if good(data, min_px):
            return as_jpeg(data)
    return None


def video_id(url_or_id):
    if not url_or_id:
        return None
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", url_or_id):
        return url_or_id
    m = _YTIMG.search(url_or_id)
    return m.group(1) if m else None


def ytm_album_cover(ytm, vid):
    """Pochette de l'album YouTube Music auquel la vidéo est rattachée."""
    if ytm is None or not vid:
        return None
    try:
        wp = ytm.get_watch_playlist(videoId=vid, limit=1)
        tr = (wp.get("tracks") or [{}])[0]
        alb = (tr.get("album") or {}).get("id")
        if alb:
            th = ytm.get_album(alb).get("thumbnails") or []
            if th:
                return try_url(th[-1]["url"])
        th = tr.get("thumbnail") or []          # « song » : miniature carrée
        if th:
            return try_url(th[-1]["url"])
    except Exception:
        return None
    return None


def video_frame(vid):
    """Image HD de la vidéo, recadrée en carré (≥ 500 px), sinon hqdefault brut."""
    if not vid:
        return None, None
    for name in ("maxresdefault", "sddefault"):
        try:
            data = fetch(f"https://i.ytimg.com/vi/{vid}/{name}.jpg")
        except Exception:
            continue
        w, h = img_size(data)
        if min(w, h) >= MIN_PX:
            sq = to_jpeg_square(data)
            if sq and good(sq):
                return sq, f"image de la vidéo ({name}, recadrée)"
    try:
        return fetch(f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"), "miniature vidéo (480×360)"
    except Exception:
        return None, None


def best_cover(first_url=None, lookups=(), vid=None, ytm=None, allow_video=True):
    """Renvoie (jpeg_bytes, source) ou (None, None).
    `lookups` : fonctions sans argument renvoyant une URL vérifiée ou None
    (iTunes, Deezer…) — appelées seulement si besoin, dans l'ordre."""
    vid = vid or video_id(first_url)
    if first_url and not _YTIMG.search(first_url):      # pas une miniature vidéo
        d = try_url(first_url)
        if d:
            return d, "identification"
    for look in lookups:
        try:
            u = look()
        except Exception:
            u = None
        d = try_url(u)
        if d:
            return d, "recherche vérifiée"
    d = ytm_album_cover(ytm, vid)
    if d:
        return d, "album YouTube Music"
    if allow_video:
        return video_frame(vid)
    return None, None
