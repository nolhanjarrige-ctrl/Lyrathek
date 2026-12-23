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
