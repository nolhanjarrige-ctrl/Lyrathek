"""Extraits audio de 30 s des propositions, gardés quelques jours."""
import hashlib
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from .. import config
from ..i18n import tr
from ..music import download, pace

PREVIEW_DIR = config.DATA_DIR / "previews"
PREVIEW_TTL = 2 * 86400              # extraits gardés 2 jours

# On écoute LA version proposée (cover, slowed, extended… ne sonnent pas pareil),
# donc l'extrait vient de sa vidéo YouTube Music, pas d'un aperçu Deezer.
# Morceau déjà téléchargé (quarantaine) -> découpé directement dans le fichier.
_PREV_SEM = threading.BoundedSemaphore(2)        # 2 yt-dlp d'extraits max
_PREV_LOCKS = {}
_PREV_LOCKS_LOCK = threading.Lock()


def _prev_key(cand):
    vid = cand.get("videoId")
    if vid:
        return "yt_" + "".join(ch for ch in vid if ch.isalnum() or ch in "-_")
    raw = cand.get("url") or f"{cand.get('artist') or ''}|{cand.get('title') or ''}".lower()
    return "q_" + hashlib.sha1(raw.encode()).hexdigest()[:16]


def _duration(path):
    try:
        p = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                            "format=duration", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True, timeout=30)
        return float(p.stdout.strip())
    except Exception:
        return 0.0


def _cut(src, dst):
    """30 s vers le refrain (≈30 % du morceau), fondu d'entrée/sortie, mp3."""
    d = _duration(src)
    n = config.PREVIEW_SECONDS
    start = 0.0 if d <= n + 5 else min(d * 0.30, d - n)
    tmp = dst.with_suffix(".part.mp3")
    fade = (f"afade=t=in:d=0.8,afade=t=out:st={max(0, n - 2)}:d=2")
    p = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.1f}",
                        "-t", str(n), "-i", str(src), "-vn", "-ac", "2",
                        "-b:a", "128k", "-af", fade, str(tmp)],
                       capture_output=True, text=True, timeout=120)
    if p.returncode != 0 or not tmp.exists():
        raise RuntimeError(f"ffmpeg : {(p.stderr or '')[-200:]}")
    tmp.replace(dst)


def _fetch_audio(cand, outdir):
    """Télécharge l'audio (sans conversion) de la version proposée."""
    pace.allowed()
    urls = []
    if cand.get("videoId"):
        urls.append(f"https://music.youtube.com/watch?v={cand['videoId']}")
    elif cand.get("url"):
        urls.append(cand["url"])
    else:
        lab = f"{cand.get('artist') or ''} {cand.get('title') or ''}".strip()
        urls += download.yt_search_urls(lab, 2) if lab else []
    last = None
    for url in urls:
        cmd = [config.YTDLP, "-f", "bestaudio[ext=m4a]/bestaudio/best",
               "--no-playlist", *download.ytdlp_common(),
               "-o", str(Path(outdir) / "src.%(ext)s"), url]
        p = download.run(cmd, timeout=180)
        files = [f for f in Path(outdir).glob("src.*") if not f.name.endswith(".part")]
        if p.returncode == 0 and files:
            return files[0]
        last = (p.stderr or p.stdout or tr("yt-dlp a échoué"))[-300:]
    raise RuntimeError(last or tr("aucune source pour l'extrait"))


def make_preview(cand, local=None):
    """Renvoie le chemin d'un mp3 de ~30 s pour ce candidat (cache)."""
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    key = ("local_" + hashlib.sha1(str(local).encode()).hexdigest()[:16]
           if local else _prev_key(cand))
    dst = PREVIEW_DIR / f"{key}.mp3"
    if dst.exists() and dst.stat().st_size > 0:
        return dst
    with _PREV_LOCKS_LOCK:
        lock = _PREV_LOCKS.setdefault(key, threading.Lock())
    with lock:                                   # même extrait demandé 2 fois
        if dst.exists() and dst.stat().st_size > 0:
            return dst
        if local and Path(local).exists():
            _cut(local, dst)
            return dst
        with _PREV_SEM:
            with tempfile.TemporaryDirectory(dir=config.TMP_DIR) as tmp:
                _cut(_fetch_audio(cand, tmp), dst)
        return dst


def purge_previews():
    now = time.time()
    for f in PREVIEW_DIR.glob("*.mp3"):
        try:
            if now - f.stat().st_mtime > PREVIEW_TTL:
                f.unlink()
        except Exception:
            pass
