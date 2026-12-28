"""Connexion, inscription, préférences du compte et clé du raccourci iPhone."""
import traceback

from .. import config, i18n
from ..i18n import tr
from ..jobs.store import PREFS, TOKENS, lang_of, set_pref
from ..music import shazam_id
from . import accounts, auth
from .handler import text


def me(site, user):
    """Ce que la page doit savoir en s'ouvrant, connecté ou non."""
    return site.send(200, {"user": user, "admin": user in config.ADMINS,
                           "shazam": shazam_id.available(),
                           "playlist": config.PLAYLIST_NAME,
                           "relogin": bool(user) and user not in TOKENS.data,
                           "signup": config.SIGNUP, "file_max": config.FILE_MAX_MB,
                           "upload_max_mb": config.UPLOAD_MAX_MB,
                           "lang": i18n.lang(),
                           "mode": (PREFS.data.get(user) or {}).get("mode") or config.MODE,
                           "downloads": config.DOWNLOADS})


def login(site, _user):
    b = site.json_body()
    user, pw = text(b, "user").lower(), text(b, "pass", strip=False)
    if not user or not pw:
        return site.send(400, {"error": tr("Identifiant et mot de passe requis.")})
    this_try = auth.new_try(site.client_ip())
    if not this_try:
        return site.send(429, {"error": tr("Trop d'essais. Réessaie dans 15 minutes.")})
    try:
        ok = auth.navidrome_login(user, pw)
    except Exception as e:
        auth.forget_try(this_try)
        print(f"[web] navidrome injoignable : {e}", flush=True)
        return site.send(502, {"error": tr("Lyrathek ne répond pas, réessaie dans un instant.")})
    if not ok or (config.USERS and user not in config.USERS):
        return site.send(401, {"error": tr("Identifiant ou mot de passe incorrect.")})
    auth.forget_try(this_try)
    print(f"[web] connexion : {user}", flush=True)
    if not lang_of(user):                    # pour les messages en arrière-plan
        set_pref(user, lang=i18n.lang())
    cookie = site.cookie(auth.COOKIE, auth.make_cookie(user), config.SESSION_DAYS * 86400)
    return site.send(200, {"user": user}, headers={"Set-Cookie": cookie})


def signup(site, _user):
    if not config.SIGNUP:
        return site.send(403, {"error": tr("Les inscriptions sont fermées pour le moment.")})
    b = site.json_body()
    user, pw = text(b, "user").lower(), text(b, "pass", strip=False)
    this_try = auth.new_try(site.client_ip())
    if not this_try:
        return site.send(429, {"error": tr("Trop d'essais. Réessaie dans 15 minutes.")})
    try:
        err = accounts.signup(text(b, "code"), user, pw, text(b, "birthday") or None)
    except Exception:
        auth.forget_try(this_try)
        traceback.print_exc()
        return site.send(502, {"error": tr("La création du compte a échoué côté "
                                           "serveur. Réessaie plus tard.")})
    if not err:                                  # tout échec compte (anti-énumération d'identifiants)
        auth.forget_try(this_try)
    if err:
        return site.send(400, {"error": err})
    try:
        auth.navidrome_login(user, pw)         # garde le jeton (playlist)
    except Exception:
        pass
    set_pref(user, lang=i18n.lang())
    accounts.welcome(user)
    cookie = site.cookie(auth.COOKIE, auth.make_cookie(user), config.SESSION_DAYS * 86400)
    return site.send(200, {"user": user}, headers={"Set-Cookie": cookie})


def logout(site, user):
    return site.send(200, {"ok": True}, headers={"Set-Cookie": site.cookie(auth.COOKIE, "", 0)})


def prefs(site, user):
    b = site.json_body()
    new = {}
    if b.get("lang") in i18n.LANGUAGES:
        new["lang"] = b["lang"]
    if b.get("mode") in ("simple", "full"):
        new["mode"] = b["mode"]
    set_pref(user, **new)
    return site.send(200, {"ok": True})


def key(site, user):
    return site.send(200, {"key": auth.key_of(user)})


def renew_key(site, user):
    return site.send(200, {"key": auth.new_key(user)})
