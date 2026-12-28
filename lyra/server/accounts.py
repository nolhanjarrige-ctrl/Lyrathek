"""Les comptes : inscription par code d'invitation, suppression, message d'accueil."""
import re
import threading
import time
import urllib.parse

from .. import config, db, navidrome, stats
from ..i18n import tr
from ..jobs import work
from ..jobs.store import ARTFOL, AUTOPL, DISC, FEED, FOLLOW, GONE, KEYS, PREFS, TOKENS, is_gone
from ..music import pending

USER_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,29}$")
WATCH_EVERY = 300                    # s entre deux lectures des comptes de Navidrome


def _all_users():
    out = []
    while True:
        page = navidrome.native("GET", f"/api/user?_start={len(out)}&_end={len(out) + 1000}") or []
        out += page
        if len(page) < 1000:
            return out


def nd_users():
    """{identifiant en minuscules: compte Navidrome}, sans le compte de service."""
    return {u["userName"].lower(): u for u in _all_users()
            if u["userName"] != config.NAVIDROME_USER or u["userName"].lower() in config.ADMINS}


def protected(user, account=None):
    """Les administrateurs ne se suppriment pas d'ici : Lyrathek resterait sans personne."""
    return (user in config.ADMINS or user == config.NAVIDROME_USER.lower()
            or bool((account or {}).get("isAdmin")))


def delete_account(admin, user):
    """Supprime un compte : dans Navidrome (avec ses playlists et ses favoris), puis
    tout ce que Lyrathek garde sur lui. Les morceaux restent : ils sont à tout le monde."""
    account = nd_users().get(user)
    if protected(user, account):
        raise ValueError(tr("Un compte administrateur ne peut pas être supprimé ici."))
    if account:
        navidrome.native("DELETE", f"/api/user/{urllib.parse.quote(account['id'])}")
    with GONE.lock:
        GONE.data[user] = {"ts": int(time.time()), "back": False}
        GONE.save()
    work.WORK.forget(user)
    for kept in (TOKENS, PREFS, AUTOPL, DISC):
        with kept.lock:
            kept.data.pop(user, None)
            kept.save()
    with KEYS.lock:
        KEYS.data = {k: v for k, v in KEYS.data.items() if user not in (k, v)}
        KEYS.save()
    for kept in (FOLLOW, ARTFOL):
        with kept.lock:
            kept.data = {k: v for k, v in kept.data.items() if v.get("user") != user}
            kept.save()
    pending.forget_user(user)
    stats.forget(user)
    with FEED.lock:
        FEED.data.pop(user, None)
        FEED.save()
    conn = db.connect()
    try:
        db.delete_user(conn, user)
    finally:
        conn.close()
    print(f"[web] compte supprimé par {admin} : {user}", flush=True)


def close_removed():
    """Déconnecte les comptes supprimés dans Navidrome même. Leurs données restent : seul
    delete_account les efface."""
    start = time.time()
    there = {u["userName"].lower() for u in _all_users()}
    if config.NAVIDROME_USER.lower() not in there:       # liste incomplète : ne rien en conclure
        return
    known = {*TOKENS.data, *KEYS.data, *PREFS.data, *FEED.data} - {config.NAVIDROME_USER.lower(), ""}
    if len(known) > 1 and not known & there:             # Navidrome reparti de zéro (disque absent ?)
        print("[web] Navidrome ne connaît plus aucun compte : personne n'est déconnecté", flush=True)
        return
    for user in known - there:
        # inscrit pendant la lecture de la liste, ou déjà fait
        if is_gone(user) or (TOKENS.data.get(user) or {}).get("ts", 0) >= start:
            continue
        with GONE.lock:
            GONE.data[user] = {"ts": int(time.time()), "back": False, "kept": True}
            GONE.save()
        for kept in (TOKENS, KEYS):
            with kept.lock:
                kept.data.pop(user, None)
                kept.save()
        work.WORK.forget(user)
        print(f"[web] compte absent de Navidrome, déconnecté : {user}", flush=True)


def watch():
    while True:
        try:
            close_removed()
        except Exception as e:
            print(f"[web] comptes de Navidrome illisibles : {e}", flush=True)
        time.sleep(WATCH_EVERY)


_SIGNUP_LOCK = threading.Lock()


def signup(code, user, password, birthday=None):
    """Crée le compte. Renvoie None si OK, sinon un message pour la personne."""
    code = (code or "").strip().upper()
    user = (user or "").strip().lower()
    if not USER_RE.match(user):
        return (tr("Identifiant : 3 à 30 caractères, lettres minuscules, chiffres, point, "
                   "tiret (ex. « marie » ou « marie.d »)."))
    if len(password or "") < 8:
        return tr("Mot de passe : 8 caractères minimum.")
    if birthday and not re.match(r"^(\d{4}-)?\d{2}-\d{2}$", birthday):
        birthday = None
    with _SIGNUP_LOCK:                       # un code = un compte, même en rafale
        conn = db.connect()
        try:
            ok, why = db.validate_invite(conn, code)
            if not ok:
                return {"code inconnu": tr("Ce code d'invitation n'existe pas. Vérifie-le "
                                           "(format LYRA-XXXX-XXXX)."),
                        "code déjà utilisé": tr("Ce code a déjà servi. Demande-en un "
                                                   "nouveau à la personne qui gère Lyrathek."),
                        "code expiré": tr("Ce code a expiré. Demande-en un nouveau.")
                        }.get(why, why)
            if user in config.ADMINS:            # nommé dans les réglages, mais sans compte Navidrome
                return tr("Ce nom d'utilisateur est déjà pris, choisis-en un autre.")
            if config.USERS and user not in config.USERS:
                return tr("Ce nom n'est pas dans la liste des comptes autorisés. Vois avec la personne "
                          "qui gère Lyrathek.")
            try:
                navidrome.create_user(user, password, user)
            except ValueError as e:
                return str(e)
            db.consume_invite(conn, code, user)
            db.create_user(conn, user, birthday=birthday, invite_code=code)
        finally:
            conn.close()
    print(f"[web] inscription : {user} (code {code[:9]}...)", flush=True)
    return None


def _invite_link(code):
    """Lien d'inscription. Sans LYRA_PUBLIC_URL, la page le complète avec
    l'adresse qu'elle utilise elle-même."""
    return f"{config.PUBLIC_URL}/?code={code}"


def invites_view():
    """Codes d'invitation pour la page Admin (actifs + 10 derniers utilisés)."""
    conn = db.connect()
    try:
        rows = db.list_invites(conn)
    finally:
        conn.close()
    now = db.now()
    active, done = [], []
    for r in rows:
        if r["used_by"]:
            st = "utilisé"
        elif r["expires_at"] and r["expires_at"] < now:
            st = "expiré"
        else:
            st = "actif"
        item = {"code": r["code"], "state": st, "note": r["note"] or "",
                "expires": (r["expires_at"] or "")[:10], "used_by": r["used_by"] or "",
                "link": _invite_link(r["code"])}
        (active if st == "actif" else done).append(item)
    return {"active": active, "done": done[:10]}


def invite_create(admin, note, days):
    note = str(note or "").strip()[:60] or None
    try:
        days = int(days) if days else None
    except (TypeError, ValueError):
        days = None
    if days is not None and not 1 <= days <= 365:
        days = None
    with _SIGNUP_LOCK:
        conn = db.connect()
        try:
            code = db.create_invite(conn, expires_days=days, note=note)
        finally:
            conn.close()
    print(f"[web] code d'invitation créé par {admin} : {code}"
          f"{' (' + note + ')' if note else ''}", flush=True)
    return {"code": code, "link": _invite_link(code)}


def invite_revoke(admin, code):
    with _SIGNUP_LOCK:
        conn = db.connect()
        try:
            ok = db.revoke_invite(conn, str(code or ""))
        finally:
            conn.close()
    if ok:
        print(f"[web] code d'invitation retiré par {admin} : {code}", flush=True)
    return ok


def welcome(user):
    server = f" {config.LISTEN_URL}" if config.LISTEN_URL else ""
    FEED.add(user, tr("👋 Bienvenue sur Lyrathek, {user} !\n\n1️⃣ Installe l'application : "
                      "Amperfy sur iPhone "
                      "(https://apps.apple.com/app/amperfy-music/id1530145038), Symfonium "
                      "ou Substreamer sur Android.\n2️⃣ Ajoute le serveur{server} avec ton "
                      "identifiant « {user} » et ton mot de passe.\n3️⃣ Ici, demande les "
                      "musiques que tu veux : écris un titre, colle un lien ou fais écouter "
                      "un son 🎧\n\nTes demandes arrivent toutes seules dans ta playlist « "
                      "{playlist_name} ».",
                      user=user, server=server, playlist_name=config.PLAYLIST_NAME))
