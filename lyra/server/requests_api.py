"""Demander un morceau : texte ou lien, extrait à reconnaître, fichier, proposition, raccourci iPhone."""
import json
import urllib.parse
from pathlib import Path

from .. import config
from ..i18n import tr
from ..jobs import artists, requests, suggestions
from ..jobs.store import FEED
from ..jobs.work import enqueue
from ..music import pace
from . import auth

UPLOAD_MAX = config.UPLOAD_MAX_MB * 1024 * 1024
OWN_FILES = (".mp3", ".m4a", ".flac", ".ogg", ".opus")   # morceaux qu'on peut ajouter


def suggest(site, user):
    return site.send(200, suggestions.suggest(user, site.params().get("q", "")))


def send(site, user):
    text = (site.json_body().get("text") or "").strip()
    if not text:
        raise ValueError(tr("Écris un titre ou colle un lien."))
    if len(text) > 500:
        raise ValueError(tr("Texte trop long (500 caractères au plus)."))
    FEED.add(user, text, kind="me")
    if not config.DOWNLOADS:
        FEED.add(user, str(pace.Off()))
        return site.send(200, {"ok": True})
    ahead = enqueue(user, requests.job_text, text)
    if ahead:
        FEED.add(user, tr("🕒 En file d'attente ({ahead} demande(s) avant la tienne).",
                          ahead=ahead))
    return site.send(200, {"ok": True})


def listen(site, user):
    n = int(site.headers.get("Content-Length") or 0)
    if n <= 0:
        raise ValueError(tr("rien reçu"))
    if n > UPLOAD_MAX:
        return site.send(413, {"error": tr("Fichier trop gros ({upload_max_mb} Mo max).",
                                           upload_max_mb=config.UPLOAD_MAX_MB)})
    ctype = (site.headers.get("Content-Type") or "").lower()
    ext = {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".m4a",
           "audio/mpeg": ".mp3", "audio/wav": ".wav", "audio/x-wav": ".wav",
           "video/mp4": ".mp4", "video/quicktime": ".mov",
           "video/webm": ".webm", "audio/aac": ".aac",
           "audio/x-m4a": ".m4a"}.get(ctype.split(";")[0].strip(), ".bin")
    tmp = site.receive_file(n, ext)
    FEED.add(user, tr("🎙️ Extrait envoyé"), kind="me")
    ahead = enqueue(user, requests.job_listen, tmp)
    if ahead:
        FEED.add(user, tr("🕒 En file d'attente ({ahead} demande(s) avant la tienne).",
                          ahead=ahead))
    return site.send(200, {"ok": True})


def upload(site, user):
    """Un morceau de la personne, à ranger dans la bibliothèque."""
    name = Path(site.params().get("name", "").replace("\\", "/")).name[:200]
    ext = Path(name).suffix.lower()
    n = int(site.headers.get("Content-Length") or 0)
    if ext not in OWN_FILES and n <= config.FILE_MAX_MB * 1024 * 1024:
        site.receive_file(n, ".bin", keep=False)     # lu en entier, sinon la réponse se perd
    if ext not in OWN_FILES:
        raise ValueError(tr("Format non pris en charge. Lyrathek accepte : {names}.",
                            names=", ".join(x[1:].upper() for x in OWN_FILES)))
    if n <= 0:
        raise ValueError(tr("rien reçu"))
    if n > config.FILE_MAX_MB * 1024 * 1024:
        return site.send(413, {"error": tr("Fichier trop gros ({file_max_mb} Mo max).",
                                           file_max_mb=config.FILE_MAX_MB)})
    tmp = site.receive_file(n, ext)
    FEED.add(user, f"📁 {name}", kind="me")
    enqueue(user, requests.job_add_file, tmp, name)
    return site.send(200, {"ok": True})


def pick(site, user):
    """Un morceau ou un artiste choisi dans les propositions."""
    b = site.json_body()
    if b.get("type") == "artist" and b.get("browseId"):
        name = str(b.get("name") or "")[:100]
        FEED.add(user, f"🎤 {name}", kind="me")
        enqueue(user, artists.show_artist, {"name": name, "browseId": str(b["browseId"])[:80],
                                            "cover": b.get("cover"), "typo": False,
                                            "alts": []}, name)
        return site.send(200, {"ok": True})
    if b.get("type") == "song" and b.get("videoId"):
        c = {k: (str(b.get(k))[:200] if b.get(k) else None)
             for k in ("videoId", "title", "artist", "album", "cover")}
        FEED.add(user, f"🎵 {c['artist'] or ''} — {c['title']}", kind="me")
        ahead = enqueue(user, requests.job_pick, c)
        if ahead:
            FEED.add(user, tr("🕒 En file d'attente ({ahead} demande(s) avant la tienne).",
                              ahead=ahead))
        return site.send(200, {"ok": True})
    raise ValueError(tr("proposition inconnue"))


def share(site, _user):
    """Raccourci iPhone « Envoyer à Lyrathek » : X-Lyra-Key + {"text": …}."""
    ip = site.client_ip()
    txt = lambda code, m: site.send(code, m, "text/plain; charset=utf-8")
    if auth.too_many_fails(ip):
        return txt(429, tr("⏳ Trop d'essais, réessaie dans 15 minutes."))
    user = auth.user_of_key((site.headers.get("X-Lyra-Key") or "").strip())
    if not user:
        auth.count_fail(ip)
        return txt(401, tr("🔑 Clé invalide : recopie-la depuis le site (Mes ajouts → "
                           "Raccourci iPhone)."))
    site.set_lang(user)
    try:
        n = int(site.headers.get("Content-Length") or 0)
        raw = site.rfile.read(min(n, 16384)).decode("utf-8", "replace")
        ctype = (site.headers.get("Content-Type") or "").lower()
        if "json" in ctype:
            body = json.loads(raw or "{}")
            text = body.get("text") or body.get("url") or ""
            if isinstance(text, list):
                text = " ".join(str(x) for x in text)
        elif "form" in ctype:
            text = (urllib.parse.parse_qs(raw).get("text") or [""])[0]
        else:
            text = raw
    except Exception:
        return txt(400, tr("❌ Je n'ai pas compris ce qui a été partagé."))
    text = str(text).strip()[:500]
    if not text:
        return txt(400, tr("❌ Rien à demander : partage un lien ou un titre."))
    print(f"[web] raccourci : {user}", flush=True)
    FEED.add(user, f"📱 {text}", kind="me")
    enqueue(user, requests.job_text, text)
    return txt(200, tr("✅ Demandé à Lyrathek ! Ouvre le site pour suivre (ou choisir si "
                       "j'hésite)."))
