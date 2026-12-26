"""Télécharger un son avec yt-dlp, et expliquer un échec en mots simples."""
import os
import re
import signal
import subprocess
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

from .. import config
from ..i18n import tr


def run(cmd, timeout=300):
    """subprocess.run, mais un arrêt emporte aussi les programmes lancés par `cmd` :
    sans cela, le ffmpeg de yt-dlp continuerait seul un direct sans fin."""
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                          errors="replace", start_new_session=True) as p:
        try:
            out, err = p.communicate(timeout=timeout)
        except BaseException:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            raise
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)


# D'un lien, un seul morceau : ni la playlist ou l'album autour, ni un direct (sans fin)
ONE_SONG = ["--no-playlist", "--playlist-items", "1", "--match-filters", "!is_live"]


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
    cmd = [config.YTDLP, "--no-warnings", "--flat-playlist", "--print", "url",
           f"scsearch{max(1, n)}:{query}"]
    p = run(cmd, timeout=60)
    if p.returncode != 0:
        return []
    return [u.strip() for u in p.stdout.splitlines()
            if u.strip().startswith("http")]


def ytdlp_once(spec, outdir):
    """Un seul essai yt-dlp -> chemin du mp3 ou exception. Nom temporaire neutre
    (on renommera proprement ensuite à partir des tags vérifiés)."""
    tmpl = str(Path(outdir) / "dl_%(id)s.%(ext)s")
    cmd = [config.YTDLP, "-f", "bestaudio/best",
           "-x", "--audio-format", "mp3", "--audio-quality", "0",
           *ytdlp_common(), *ONE_SONG, "-o", tmpl, spec]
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
                        return ytdlp_once(yt_url, outdir)
                    except Exception as e:
                        last = e
                        print(f"[yt] essai suivant ({e})", flush=True)
                continue
            if spec.startswith("scsearch"):
                n = config.SOUNDCLOUD_TRIES
                for url in soundcloud_urls(spec.split(":", 1)[1], n):
                    try:
                        return ytdlp_once(url, outdir)
                    except Exception as e:
                        last = e
                continue
            return ytdlp_once(spec, outdir)            # URL directe
        except Exception as e:
            last = e
            print(f"[dl] échec « {spec[:60]} » : {e}", flush=True)
    raise last or RuntimeError(tr("aucune source téléchargeable"))


def test_download():
    """Essaie un tout petit téléchargement (10 Ko d'une vidéo publique, la
    première de YouTube). Renvoie None si tout va bien, sinon la raison."""
    with tempfile.TemporaryDirectory(dir=config.TMP_DIR) as tmp:
        try:
            p = run([config.YTDLP, "--test", "-f", "bestaudio/best", "--no-playlist", *ytdlp_common(),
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
            or "[drm]" in m or "no video" in m or "private video" in m or "removed" in m):
        return tr("introuvable / indisponible")
    if "timed out" in m or "timeout" in m:
        return tr("trop long (timeout)")
    if "dossier de musique introuvable" in m:
        return tr("la musique est introuvable : disque ou NAS débranché ?")
    if "no space left" in m:
        return tr("plus de place sur le disque")
    if "permission denied" in m or "read-only file system" in m:
        return tr("le dossier de musique n'est pas modifiable")
    return ((msg or "").strip() or tr("erreur inconnue")).splitlines()[-1][:70]
