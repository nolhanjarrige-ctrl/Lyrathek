"""Trouver la musique d'un extrait : TikTok, Instagram, Short…"""
import json
import re
import urllib.request
from pathlib import Path

from .. import config
from ..i18n import tr
from . import download, shazam_id, webpage

_SONG_RE = re.compile(
    r"(?:nom\s+de\s+la\s+(?:chanson|musique)|chanson|musique|titre|song\s*name"
    r"|song|music|title|track)\s*[:\-–]\s*(.+)", re.I)
_GENERIC_SOUND = [
    "original sound", "original audio", "âm thanh gốc", "som original",
    "suono originale", "originalton", "sonido original", "son original",
    "sunet original", "sonido oficial", "오리지널 사운드", "オリジナル楽曲",
    "オリジナル音源", "原声", "原聲",
]


_STYLE_TAG = re.compile(r"#(funk|phonk|montagem|mtg|remix|mashup|slowed|spedup|nightcore|hardtekk?|jersey)", re.I)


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


def clip_info(url):
    """Ce que le site dit de l'extrait (titre, légende, son, auteur) ; {} s'il ne répond pas."""
    try:
        p = download.run([config.YTDLP, "--skip-download", "-J", *download.ytdlp_common(), url], timeout=90)
        return (json.loads(p.stdout) or {}) if p.returncode == 0 else {}
    except Exception:
        return {}


def clip_to_query(d):
    """clip_info() -> chaîne « artiste titre » ou titre, ou None."""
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


def clip_searches(d, page=None):
    """Les recherches à tenter quand rien n'est sûr : le titre lu, puis l'auteur du son (souvent
    le DJ) et les mots de la légende, avec le style annoncé par les hashtags."""
    text = f"{d.get('description') or ''} {d.get('title') or ''}"
    style = " ".join(dict.fromkeys(w.lower() for w in _STYLE_TAG.findall(text)))
    words = _clean_song(re.sub(r"https?://\S+|@[\w.]+|[^\w\s'’&-]", " ", re.sub(r"#\w+", " ", d.get("description")
                                                                             or d.get("title") or "")))
    page = page or {}
    sound = page.get("title") or d.get("track") or ""
    author = page.get("artist") or d.get("artist") or ""
    out = [clip_to_query(d)]
    if sound and not _is_generic_sound(sound):
        out.append(f"{author} {sound}")
    elif author:
        out.append(f"{author} {style or 'remix'}")
    if words and len(words.split()) <= 10:
        out.append(f"{words} {style}")
    return list(dict.fromkeys(q.strip() for q in out if q and q.strip()))


def resolve_url(url):
    """Suit les redirections (vm.tiktok.com/… -> www.tiktok.com/@x/photo/…)."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.geturl()
    except Exception as e:
        print(f"[tiktok] redirection non suivie : {e}", flush=True)
        return url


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
    item = webpage.find_key(data, "itemStruct") or {}
    music = item.get("music") or webpage.find_key(data, "music") or {}
    if not isinstance(music, dict) or not music.get("title"):
        code = webpage.find_key(data, "statusCode")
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


def tiktok_fallback(mu, reply, folder):
    """Shazam n'a rien donné (ou rien à écouter) : on se sert de la page TikTok, `mu`
    (tiktok_page_music).
    1) étiquette musique officielle si ce n'est pas un « son original » ;
    2) sinon on télécharge le son du post dans `folder` (son.mp3) et on le passe à Shazam.
    Renvoie (infos {"artist", "title"…} ou None, reconnu à l'oreille ?)."""
    if not mu:
        return None, False
    if (not mu["original"] and not _is_generic_sound(mu["title"], mu["uploader"])
            and mu["artist"] and not _is_generic_sound(mu["artist"], mu["uploader"])):
        reply(tr("🎯 Reconnu (TikTok) : {artist} — {title}",
                 artist=mu['artist'], title=mu['title']))
        return {"artist": mu["artist"], "title": mu["title"]}, False
    if mu["play_url"]:
        try:
            f = Path(folder) / "son.mp3"
            req = urllib.request.Request(mu["play_url"], headers={
                "User-Agent": _UA_DESKTOP, "Referer": "https://www.tiktok.com/"})
            with urllib.request.urlopen(req, timeout=60) as r:
                f.write_bytes(r.read())
            return shazam_id.recognize_file(f), True
        except Exception as e:
            print(f"[tiktok] son du post : {e}", flush=True)
    return None, False
