"""Écouter un extrait d'une proposition."""
import threading

from ..i18n import tr
from ..jobs import previews
from ..jobs.store import FEED
from ..music import pending
from . import feed_api


def find_choice(user, mid, data):
    """(candidat complet, fichier local ou None) pour un bouton de choix encore
    actif du fil de `user`. None si expiré / pas à lui."""
    if data.startswith("ar:"):
        raw = FEED.get(user, mid)
        if not raw or raw.get("kind") != "artist" or raw.get("used"):
            return None
        tracks = (raw.get("extra") or {}).get("tracks") or []
        try:
            k = int(data[3:])
        except ValueError:
            return None
        return (tracks[k], None) if 0 <= k < len(tracks) else None
    it = next((x for x in feed_api.feed_view(user) if x["id"] == mid), None)
    if not it or data not in {b["data"] for b in it["buttons"]}:
        return None
    parts = data.split(":")
    info = pending.load_pending().get(parts[1]) or {}
    cands = info.get("candidates") or []
    if parts[0] == "pk" and len(parts) == 3:
        k = int(parts[2])
    elif parts[0] == "ok" and not info.get("predl"):
        k = 0
    else:
        return None
    if k >= len(cands):
        return None
    # Quarantaine : le fichier téléchargé est l'audio du candidat n°1
    local = info.get("path") if (k == 0 and not info.get("predl")) else None
    return cands[k], local


def warm_choices(user, mid):
    """Prépare en arrière-plan les extraits d'un message de choix."""
    previews.purge_previews()
    it = next((x for x in feed_api.feed_view(user) if x["id"] == mid), None)
    for b in (it or {}).get("buttons") or []:
        if not b.get("cand"):
            continue
        got = find_choice(user, mid, b["data"])
        if got:
            threading.Thread(target=_warm_one, args=got, daemon=True).start()


def _warm_one(cand, local):
    try:
        previews.make_preview(cand, local)
    except Exception as e:
        print(f"[web] extrait impossible ({cand.get('artist')} — "
              f"{cand.get('title')}) : {str(e)[:120]}", flush=True)


def preview(site, user):
    q = site.params()
    got = find_choice(user, q.get("id", ""), q.get("d", ""))
    if not got:
        return site.send(404, {"error": tr("Proposition expirée.")})
    try:
        path = previews.make_preview(*got)
    except Exception as e:
        print(f"[web] extrait : {str(e)[:200]}", flush=True)
        return site.send(502, {"error": tr("Extrait indisponible.")})
    data = path.read_bytes()
    size = len(data)
    start, end, code = 0, size - 1, 200
    rng = site.headers.get("Range") or ""
    if rng.startswith("bytes="):                 # Safari l'exige
        a_, _, b_ = rng[6:].split(",")[0].partition("-")
        try:
            if a_:
                start = int(a_)
                end = min(int(b_), size - 1) if b_ else size - 1
            else:                                # « bytes=-500 »
                start = max(0, size - int(b_))
            if start > end or start >= size:
                raise ValueError
            code = 206
        except ValueError:
            site.send_response(416)
            site.send_header("Content-Range", f"bytes */{size}")
            site.end_headers()
            return
    body = data[start:end + 1]
    site.send_response(code)
    site.send_header("Content-Type", "audio/mpeg")
    site.send_header("Accept-Ranges", "bytes")
    site.send_header("Content-Length", str(len(body)))
    if code == 206:
        site.send_header("Content-Range", f"bytes {start}-{end}/{size}")
    site.send_header("Cache-Control", "private, max-age=3600")
    site.end_headers()
    site.wfile.write(body)


def warm(site, user):
    warm_choices(user, site.json_body().get("id") or "")
    return site.send(200, {"ok": True})
