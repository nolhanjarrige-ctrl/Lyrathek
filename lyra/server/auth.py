"""Qui est là ? Cookie de connexion, clé du raccourci iPhone, limite des essais."""
import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
import urllib.parse
import urllib.request

from .. import config
from ..jobs.store import GONE, KEYS, TOKENS, is_gone

COOKIE = "lyra_session"

_SECRET = {"key": None}


def _sign(payload):
    if _SECRET["key"] is None:
        _SECRET["key"] = config.secret()
    return hmac.new(_SECRET["key"], payload.encode(), hashlib.sha256).hexdigest()[:32]


def make_cookie(user):
    exp = int(time.time()) + config.SESSION_DAYS * 86400
    raw = base64.urlsafe_b64encode(user.encode()).decode().rstrip("=")
    payload = f"{raw}.{exp}"
    return f"{payload}.{_sign(payload)}"


def read_cookie(header):
    if not header:
        return None
    for part in header.split(";"):
        k, _, v = part.strip().partition("=")
        if k != COOKIE:
            continue
        try:
            raw, exp, sig = v.split(".")
            if not hmac.compare_digest(sig, _sign(f"{raw}.{exp}")):
                return None
            if int(exp) < time.time():
                return None
            user = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode()
            if config.USERS and user not in config.USERS:
                return None
            if int(exp) - config.SESSION_DAYS * 86400 <= (GONE.data.get(user) or {"ts": 0})["ts"]:
                return None
            return user
        except Exception:
            return None
    return None


def navidrome_login(user, password):
    """Vérifie les identifiants auprès de Navidrome (API Subsonic, ping).
    Si OK, garde le jeton (pas le mot de passe) pour la playlist."""
    salt = secrets.token_hex(6)
    token = hashlib.md5((password + salt).encode()).hexdigest()
    q = {"u": user, "t": token, "s": salt, "v": "1.16.1", "c": "lyra-web",
         "f": "json"}
    url = f"{config.NAVIDROME_URL}/rest/ping?{urllib.parse.urlencode(q)}"
    with urllib.request.urlopen(url, timeout=15) as r:
        res = json.loads(r.read().decode("utf-8"))["subsonic-response"]
    ok = res.get("status") == "ok"
    if ok:
        if is_gone(user):                        # recréé depuis : un compte tout neuf
            with GONE.lock:
                GONE.data[user]["back"] = True
                GONE.save()
        with TOKENS.lock:
            TOKENS.data[user] = {"t": token, "s": salt, "ts": time.time()}
            TOKENS.save()
    return ok


def key_of(user):
    return KEYS.data.get(user)


def new_key(user):
    k = "lyra_" + secrets.token_urlsafe(24)
    with KEYS.lock:
        KEYS.data[user] = k
        KEYS.save()
    return k


def user_of_key(k):
    if not k:
        return None
    for user, v in list(KEYS.data.items()):
        if hmac.compare_digest(v.encode(), k.encode()):
            if config.USERS and user not in config.USERS:
                return None
            return user
    return None


TRIES, TRIES_TIME = 8, 900          # essais ratés par adresse, en 15 minutes
_FAILS = {}                         # ip -> [heures des essais]
_FAILS_LOCK = threading.Lock()


def new_try(ip):
    """Compte un essai AVANT de le vérifier : cent essais envoyés ensemble ne passent pas tous.
    None s'il y en a eu trop, sinon de quoi l'effacer (forget_try) s'il n'est pas raté."""
    now = time.time()
    with _FAILS_LOCK:
        if len(_FAILS) > 1000:
            for x in [x for x, times in _FAILS.items() if now - times[-1] >= TRIES_TIME]:
                del _FAILS[x]
        times = [t for t in _FAILS.get(ip, []) if now - t < TRIES_TIME]
        if len(times) >= TRIES:
            return None
        _FAILS[ip] = [*times, now]
    return ip, now


def forget_try(it):
    ip, when = it
    with _FAILS_LOCK:
        times = _FAILS.get(ip, [])
        if when in times:
            times.remove(when)
        if not times:
            _FAILS.pop(ip, None)
