"""Connexion, inscription, préférences du compte et clé du raccourci iPhone."""
import traceback

from .. import config, i18n
from ..i18n import tr
from ..jobs.store import PREFS, TOKENS, lang_of, set_pref
from ..music import shazam_id
from . import accounts, auth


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
    ip = site.client_ip()
    if auth.too_many_fails(ip):
        return site.send(429, {"error": tr("Trop d'essais. Réessaie dans 15 minutes.")})
    b = site.json_body()
    user = (b.get("user") or "").strip().lower()
    pw = b.get("pass") or ""
    if not user or not pw:
        return site.send(400, {"error": tr("Identifiant et mot de passe requis.")})
    ok = False
    try:
        ok = auth.navidrome_login(user, pw)
    except Exception as e:
        print(f"[web] navidrome injoignable : {e}", flush=True)
        return site.send(502, {"error": tr("Lyrathek ne répond pas, réessaie dans un instant.")})
    if not ok or (config.USERS and user not in config.USERS):
        auth.count_fail(ip)
        return site.send(401, {"error": tr("Identifiant ou mot de passe incorrect.")})
    print(f"[web] connexion : {user}", flush=True)
    if not lang_of(user):                    # pour les messages en arrière-plan
        set_pref(user, lang=i18n.lang())
    cookie = site.cookie(auth.COOKIE, auth.make_cookie(user), config.SESSION_DAYS * 86400)
    return site.send(200, {"user": user}, headers={"Set-Cookie": cookie})


def signup(site, _user):
    if not config.SIGNUP:
        return site.send(403, {"error": tr("Les inscriptions sont fermées pour le moment.")})
    ip = site.client_ip()
    if auth.too_many_fails(ip):
        return site.send(429, {"error": tr("Trop d'essais. Réessaie dans 15 minutes.")})
    b = site.json_body()
    try:
        err = accounts.signup(b.get("code"), b.get("user"), b.get("pass") or "",
                              (b.get("birthday") or "").strip() or None)
    except Exception:
        traceback.print_exc()
        return site.send(502, {"error": tr("La création du compte a échoué côté "
                                           "serveur. Réessaie plus tard.")})
    if err:
        if "code" in err.lower():                # on ne compte que les codes faux
            auth.count_fail(ip)
        return site.send(400, {"error": err})
    user = b["user"].strip().lower()
    try:
        auth.navidrome_login(user, b["pass"])         # garde le jeton (playlist)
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
