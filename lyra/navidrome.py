"""Appels à Navidrome avec le compte de service (LYRA_NAVIDROME_USER)."""
import hashlib
import json
import secrets
import time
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
