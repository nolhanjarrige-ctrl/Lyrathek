"""L'onglet Admin. Les droits sont vérifiés par app.py (voir routes.py)."""
import os
import shutil
import sys
import threading
import time
import urllib.error
from pathlib import Path

from .. import backup, config, stats, updates
from ..i18n import tr
from ..jobs import arrivals, holidays, tag_repair, work
from ..jobs.store import FEED, FETES, KEYS, TOKENS
from ..jobs.work import enqueue_lot
from ..music import download, history, holiday_calendar, pace, pending, style
from . import accounts


def downloads_view():
    return {"on": config.DOWNLOADS, "locked": config.fixed("LYRA_DOWNLOADS"),
            "hour": pace.usage(), "total": config.HOURLY_TOTAL, "user": config.HOURLY_USER}


def admin_view():
    """Vue d'ensemble pour les comptes admin (lecture seule)."""
    now, week = time.time(), 7 * 86400
    added = history.load_added()
    choices = pending.load_pending()
    try:
        known = accounts.nd_users()
    except Exception as e:
        print(f"[web] comptes de Navidrome illisibles : {e}", flush=True)
        known = {}
    users = set(FEED.data) | {e["user"] for e in added if e.get("user")} | set(known)
    out = []
    for u in sorted(users):
        items = FEED.items(u)
        recent = [i for i in items if now - i["ts"] < week]
        mine = [e for e in added if e.get("user") == u and not e.get("undone")]
        out.append({
            "user": u, "can_delete": not accounts.protected(u, known.get(u)),
            "last": max([i["ts"] for i in items] or [0]),
            "asked": sum(1 for i in recent if i.get("kind") == "me"),
            "added": sum(1 for e in mine if now - e["ts"] < week),
            "fails": sum(1 for i in recent if i["text"].startswith(("❌", "⏱️", "🤷"))),
            "waiting": sum(1 for i in choices.values() if i.get("user") == u),
            "lost": sum(1 for e in mine if arrivals.added_status(e) == "lost"),
            "playlist": u in TOKENS.data, "shortcut": u in KEYS.data,
            "feed": [{"ts": i["ts"], "kind": i.get("kind"),
                      "text": i["text"][:160]} for i in items[-25:]][::-1]})
    out.sort(key=lambda x: x["last"], reverse=True)
    busy = work.busy_info("")
    return {"users": out, "queue": work.WORK.waiting(),
            "running": work.STATE["current"], "busy": busy["busy"], "fetes": holidays.fetes_view(),
            "downloads": downloads_view(), "updates": updates.view(), "style": style.view(),
            "backups": backup.listing()}


def overview(site, user):
    return site.send(200, admin_view())


# --- Comptes et invitations ----------------------------------------------------
def delete_user(site, user):
    who = str(site.json_body().get("user") or "").strip().lower()
    if not who:
        raise ValueError(tr("introuvable"))
    try:
        accounts.delete_account(user, who)
    except urllib.error.URLError as e:
        print(f"[web] suppression de {who} : {e}", flush=True)
        return site.send(502, {"error": tr("Navidrome n'a pas accepté la demande. "
                                           "Réessaie dans un instant.")})
    return site.send(200, {"ok": True})


def invites(site, user):
    return site.send(200, accounts.invites_view())


def new_invite(site, user):
    b = site.json_body()
    return site.send(200, accounts.invite_create(user, b.get("note"), b.get("days")))


def revoke_invite(site, user):
    return site.send(200, {"ok": accounts.invite_revoke(user, site.json_body().get("code"))})


# --- Pays des artistes -----------------------------------------------------------
def origins(site, user):
    return site.send(200, {"artists": stats.origins()})


def set_origin(site, user):
    b = site.json_body()
    name, country = str(b.get("artist") or "").strip(), str(b.get("country") or "")
    if name not in {a["name"] for a in stats.origins()}:
        raise ValueError(tr("introuvable"))
    stats.set_country(name, country, manual=True) if country else stats.ask_again(name)
    return site.send(200, {"ok": True})


# --- Réglages : téléchargements et mises à jour ----------------------------------
def _switch(site, key, on):
    """Écrit un réglage oui/non. False : refusé, et la réponse est déjà partie."""
    if config.fixed(key):
        site.send(409, {"error": tr("Ce réglage est imposé par la variable {key} du serveur.", key=key)})
        return False
    try:
        config.save({key: "1" if on else "0"})
    except OSError as e:
        print(f"[web] réglages non écrits : {e}", flush=True)
        site.send(500, {"error": tr("Lyrathek n'a pas le droit d'écrire dans {file}.",
                                    file=config.CONFIG_FILE)})
        return False
    return True


def downloads(site, user):
    """L'administrateur active ou coupe les téléchargements."""
    on = bool(site.json_body().get("on"))
    if not _switch(site, "LYRA_DOWNLOADS", on):
        return None
    config.DOWNLOADS = on
    print(f"[web] téléchargements {'activés' if on else 'coupés'} par {user}", flush=True)
    return site.send(200, downloads_view())


def test_download(site, user):
    why = download.test_download()
    return site.send(200, {"ok": not why, "why": why})


def style_view(site, user):
    return site.send(200, style.view())


def style_switch(site, user):
    """L'administrateur installe ou efface la reconnaissance du style."""
    on = bool(site.json_body().get("on"))
    (style.install if on else style.turn_off)()
    print(f"[web] reconnaissance du style {'demandée' if on else 'coupée'} par {user}", flush=True)
    return site.send(200, style.view())


def check_updates(site, user):
    try:
        version = updates.latest()
        new = updates.newer(version)
        ready = new and updates.ready(version)
    except OSError as e:
        print(f"[web] dernière version inconnue : {e}", flush=True)
        return site.send(502, {"error": tr("GitHub ne répond pas. Réessaie plus tard.")})
    return site.send(200, {"latest": version, "newer": new, "ready": ready})


def _cannot_update(site):
    """True : Lyrathek ne sait pas se mettre à jour ici, et la réponse est partie."""
    if updates.view()["can"]:
        return False
    site.send(409, {"error": tr("Lyrathek ne peut pas se mettre à jour tout seul ici.")})
    return True


def update_now(site, user):
    if _cannot_update(site):
        return None
    updates.ask()
    print(f"[web] mise à jour demandée par {user}", flush=True)
    return site.send(200, updates.view())


def auto_updates(site, user):
    if _cannot_update(site):
        return None
    on = bool(site.json_body().get("on"))
    if not _switch(site, "LYRA_AUTO_UPDATE", on):
        return None
    config.AUTO_UPDATE = on
    print(f"[web] mises à jour automatiques {'activées' if on else 'coupées'} par {user}", flush=True)
    return site.send(200, updates.view())


# --- Sauvegardes -----------------------------------------------------------------
def get_backup(site, user):
    """Une sauvegarde à garder ailleurs."""
    name = site.params().get("name", "")
    if name not in [b["name"] for b in backup.listing()]:
        return site.send(404, {"error": tr("introuvable")})
    with open(backup.FOLDER / name, "rb") as f:
        site.send_response(200)
        site.send_header("Content-Type", "application/zip")
        site.send_header("Content-Length", str(os.fstat(f.fileno()).st_size))
        site.send_header("Content-Disposition", f'attachment; filename="{name}"')
        site.send_header("Cache-Control", "no-store")
        site.send_header("X-Content-Type-Options", "nosniff")
        site.end_headers()
        shutil.copyfileobj(f, site.wfile)


def new_backup(site, user):
    backup.create()
    return site.send(200, {"backups": backup.listing()})


def restore(site, user):
    """Restaure une sauvegarde du serveur (?name=) ou envoyée, puis relance Lyrathek."""
    name = site.params().get("name", "")
    if name:
        if name not in [b["name"] for b in backup.listing()]:
            return site.send(404, {"error": tr("introuvable")})
        backup.restore(backup.FOLDER / name)
    else:
        n = site.content_length()
        if n <= 0:
            raise ValueError(tr("rien reçu"))
        if n > backup.MAX_SIZE:
            raise ValueError(tr("Cette sauvegarde est trop grosse."))
        tmp = site.receive_file(n, ".zip")
        try:
            backup.restore(tmp)
        finally:
            Path(tmp).unlink(missing_ok=True)
    print(f"[web] restauration demandée par {user} : Lyrathek redémarre", flush=True)
    site.send(200, {"ok": True})
    threading.Timer(1, lambda: os.execv(
        sys.executable, [sys.executable, *sys.orig_argv[1:]])).start()


# --- Réparer les tags --------------------------------------------------------------
def tags_view(site, user):
    offset = site.params().get("offset", "0")
    return site.send(200, tag_repair.view(int(offset) if offset.isdigit() else 0))


def tags_do(site, user):
    """{"do": "scan" | "undo" | "stop"}, ou {"do": "apply", "all": tout sauf `ids` ? sinon eux seuls, "ids": […]}"""
    b = site.json_body(limit=1024 * 1024)
    what, ids = b.get("do"), b.get("ids") or []
    if what == "apply":
        if not isinstance(ids, list):
            raise ValueError(tr("introuvable"))
        tag_repair.apply({str(x) for x in ids}, bool(b.get("all")))
    elif what in ("scan", "undo", "stop"):
        getattr(tag_repair, what)()
    else:
        raise ValueError(tr("introuvable"))
    print(f"[web] tags de la bibliothèque : {what} par {user}", flush=True)
    return site.send(200, tag_repair.view())


# --- Playlists de fêtes ----------------------------------------------------------
def holiday(site, user):
    """Essaie une playlist de fête hors saison (3 jours), ou l'arrête."""
    b = site.json_body()
    key = str(b.get("key") or "")
    if key not in holiday_calendar.BY_KEY:
        return site.send(404, {"error": tr("fête inconnue")})
    owner = holidays.fete_owner()
    if not owner:
        return site.send(409, {"error": tr("aucun compte admin connecté au site "
                                           "(reconnecte-toi une fois)")})
    st = FETES.data.get(key) or {}
    if b.get("stop"):
        with FETES.lock:
            st["until"] = 0
            FETES.data[key] = st
            FETES.save()
        holidays.fete_tick()
        return site.send(200, {"ok": True})
    tag = next((x["tag"] for x in holiday_calendar.upcoming() if x["key"] == key), "")
    with FETES.lock:
        if st.get("tag") != tag:
            st = {"tag": tag, "pid": None, "final": {}, "tried": {}}
        st["until"] = time.time() + 3 * 86400     # gardée 3 jours (essai)
        FETES.data[key] = st
        FETES.save()
    enqueue_lot(owner, holidays.job_fete, key, tag, True)
    return site.send(200, {"ok": True})
