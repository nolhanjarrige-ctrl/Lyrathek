"""Appels à Navidrome : compte de service (LYRA_NAVIDROME_USER), et premier compte."""
import hashlib
import json
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config
from .i18n import tr


def call(endpoint, **params):
    """Appel de l'API Subsonic. Le mot de passe ne part jamais en clair."""
    salt = secrets.token_hex(6)
    token = hashlib.md5((config.NAVIDROME_PASSWORD + salt).encode()).hexdigest()
    q = {"u": config.NAVIDROME_USER, "t": token, "s": salt, "v": "1.16.1",
         "c": "lyra", "f": "json", **params}
    url = f"{config.NAVIDROME_URL}/rest/{endpoint}?{urllib.parse.urlencode(q)}"
    with urllib.request.urlopen(url, timeout=15) as r:
        res = json.loads(r.read().decode("utf-8"))["subsonic-response"]
    if res.get("status") != "ok":
        raise RuntimeError(f"Navidrome : {res.get('error')}")
    return res


def start_scan():
    """Demande à Navidrome de relire la bibliothèque (compte administrateur requis).
    Si une relecture est en cours, attend sa fin : elle a pu passer avant le
    dernier morceau, et Navidrome ignorerait la demande."""
    end = time.time() + 600
    while (call("getScanStatus").get("scanStatus") or {}).get("scanning") and time.time() < end:
        time.sleep(3)
    call("startScan")


# --- API native (celle de l'interface de Navidrome) ---------------------------
def request(url, path, body=None, token=None, timeout=15):
    """Réponse JSON de Navidrome ; urllib.error.HTTPError si elle est négative."""
    req = urllib.request.Request(
        url.rstrip("/") + path, data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 **({"X-ND-Authorization": f"Bearer {token}"} if token else {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"null")


def is_new(url):
    """True : Navidrome n'a encore aucun compte. False : il en a. None : personne
    ne répond, ou ce n'est pas Navidrome."""
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/app/", timeout=5) as r:
            page = r.read(200_000).decode("utf-8", "replace")
    except (OSError, ValueError):
        return None
    m = re.search(r'firstTime\\?":\s*(true|false)', page)
    return m[1] == "true" if m else None


def answers():
    """Navidrome répond-il ? (sans compte)"""
    try:
        with urllib.request.urlopen(config.NAVIDROME_URL + "/ping", timeout=5) as r:
            return r.status == 200
    except (OSError, ValueError):
        return False


def create_first(url, user, password):
    """Premier compte, administrateur. Navidrome refuse dès qu'un compte existe."""
    return request(url, "/auth/createAdmin", {"username": user, "password": password})


def login(url, user, password):
    """{token, isAdmin…}, ou None si l'identifiant ou le mot de passe est faux."""
    try:
        return request(url, "/auth/login", {"username": user, "password": password})
    except urllib.error.HTTPError as e:
        if e.code == 401:
            return None
        raise


def first_admin():
    """Installation sans questions : si Navidrome est neuf, crée le compte donné
    dans les réglages. Attend qu'il ait fini de démarrer (5 minutes au plus)."""
    end = time.time() + 300
    while time.time() < end:
        new = is_new(config.NAVIDROME_URL)
        if new is not None:
            if new:
                create_first(config.NAVIDROME_URL, config.NAVIDROME_USER, config.NAVIDROME_PASSWORD)
                print(f"[navidrome] compte administrateur créé : {config.NAVIDROME_USER}", flush=True)
            return
        time.sleep(3)
    print(f"[navidrome] ne répond pas : {config.NAVIDROME_URL}", flush=True)


# --- Avec le compte de service, administrateur ------------------------------
def admin_token():
    """Jeton de l'API native de Navidrome (compte admin)."""
    req = urllib.request.Request(
        f"{config.NAVIDROME_URL}/auth/login", method="POST",
        data=json.dumps({"username": config.NAVIDROME_USER,
                         "password": config.NAVIDROME_PASSWORD}).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        res = json.loads(r.read().decode("utf-8"))
    if not res.get("isAdmin"):
        raise RuntimeError(tr("le compte {navidrome_user} n'est pas administrateur dans "
                              "Navidrome",
                              navidrome_user=config.NAVIDROME_USER))
    return res["token"]


def create_user(user, password, name):
    tok = admin_token()
    req = urllib.request.Request(
        f"{config.NAVIDROME_URL}/api/user", method="POST",
        data=json.dumps({"userName": user, "name": name or user,
                         "password": password, "isAdmin": False}).encode(),
        headers={"Content-Type": "application/json",
                 "x-nd-authorization": f"Bearer {tok}"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        if e.code in (400, 409, 422) or "exist" in body.lower() or "unique" in body.lower():
            raise ValueError(tr("Ce nom d'utilisateur est déjà pris, choisis-en un autre."))
        raise RuntimeError(f"Navidrome HTTP {e.code} : {body[:200]}")


_ADMIN = {"t": None, "ts": 0}


def native(method, path, data=None, headers=None, timeout=30):
    """API native de Navidrome avec le compte admin du site."""
    if not _ADMIN["t"] or time.time() - _ADMIN["ts"] > 1800:
        _ADMIN["t"], _ADMIN["ts"] = admin_token(), time.time()
    req = urllib.request.Request(f"{config.NAVIDROME_URL}{path}", data=data, method=method,
                                 headers={"X-ND-Authorization": f"Bearer {_ADMIN['t']}",
                                          **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    try:
        return json.loads(raw or b"null")
    except ValueError:
        return None


def admin_call(endpoint, **params):
    """Appel Subsonic avec le compte admin du site. Comme call(), le mot de passe ne
    part jamais en clair : jeton salt+md5 à usage unique (l'ancien « p=enc:<hex> »
    était réversible et se retrouvait dans les journaux de Navidrome et des relais)."""
    salt = secrets.token_hex(6)
    token = hashlib.md5((config.NAVIDROME_PASSWORD + salt).encode()).hexdigest()
    q = urllib.parse.urlencode({"u": config.NAVIDROME_USER, "t": token, "s": salt,
                                "v": "1.16.1", "c": "lyra-web", "f": "json", **params})
    return urllib.request.urlopen(f"{config.NAVIDROME_URL}/rest/{endpoint}?{q}", timeout=20)
