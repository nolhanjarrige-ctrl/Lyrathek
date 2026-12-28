"""La base des deux serveurs HTTP (le site et l'assistant de démarrage) : lire une demande, répondre."""
import http.client
import ipaddress
import json
import os
import re
import tempfile
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from .. import config, files, i18n
from ..i18n import tr


def text(b, key, strip=True):
    """Un texte du corps de la demande ; "" s'il manque ou si c'est autre chose."""
    value = b.get(key)
    if not isinstance(value, str):
        return ""
    return value.strip() if strip else value


def _address(value):
    """Adresse IP, ou None. ::ffff:a.b.c.d est a.b.c.d."""
    try:
        addr = ipaddress.ip_address(value)
    except ValueError:
        return None
    return getattr(addr, "ipv4_mapped", None) or addr


def _trusted(value):
    addr = _address(value)
    return addr is not None and any(addr in n for n in config.TRUSTED_PROXIES)


class BaseHandler(BaseHTTPRequestHandler):
    server_version = "LyraWeb"
    timeout = 60                    # s sans rien recevoir : un téléphone qui a perdu le réseau
    answering = False               # la réponse a commencé
    path, headers = "", http.client.HTTPMessage()        # d'une demande illisible, pour le journal
    HEADERS = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",       # de chaque réponse
               "X-Frame-Options": "DENY", "Content-Security-Policy": files.CSP}

    # -- la demande
    def client_ip(self):
        """Adresse du visiteur. Les en-têtes de relais ne comptent que si la
        connexion vient d'un relais de confiance (LYRA_TRUSTED_PROXIES)."""
        remote = self.client_address[0]
        if not _trusted(remote):
            return remote
        if config.CLOUDFLARE and (cf := self.headers.get("CF-Connecting-IP", "").strip()):
            return cf
        # Chaque relais AJOUTE à la fin (parfois une nouvelle ligne) : la dernière valeur qui n'est
        # pas un relais de confiance est le visiteur, les précédentes peuvent être inventées.
        xff = [x.strip() for x in ",".join(self.headers.get_all("X-Forwarded-For", [])).split(",") if x.strip()]
        return next((x for x in reversed(xff) if not _trusted(x)), xff[-1] if xff else remote)

    def params(self):
        """Paramètres de l'adresse : {nom: première valeur}."""
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        return {k: v[0] for k, v in q.items()}

    def content_length(self):
        """Taille annoncée. Négative, elle ferait lire sans fin : refusée, comme tout ce qui n'est pas un nombre."""
        n = (self.headers.get("Content-Length") or "0").strip()
        if not re.fullmatch(r"[0-9]{1,18}", n):
            raise ValueError(tr("requête refusée"))
        return int(n)

    def read(self, n):
        """Au plus `n` octets du corps ; ValueError si l'envoi s'arrête en route."""
        try:
            return self.rfile.read(n)
        except OSError as e:
            raise ValueError(tr("L'envoi a été coupé. Réessaie.")) from e

    def json_body(self, limit=64 * 1024):
        """Le corps de la demande, toujours un dictionnaire."""
        n = self.content_length()
        if n > limit:
            raise ValueError(tr("trop gros"))
        try:
            b = json.loads(self.read(n) or b"{}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            b = None
        if not isinstance(b, dict):
            raise ValueError(tr("requête refusée"))
        return b

    def receive_file(self, n, ext, keep=True):
        """Corps de la requête -> fichier temporaire. Un envoi coupé est refusé."""
        fd, tmp = tempfile.mkstemp(prefix="web_", suffix=ext, dir=str(config.TMP_DIR))
        left = n
        try:
            with os.fdopen(fd, "wb") as f:
                while left > 0:
                    chunk = self.read(min(65536, left))
                    if not chunk:
                        raise ValueError(tr("L'envoi a été coupé. Réessaie."))
                    f.write(chunk)
                    left -= len(chunk)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
        if not keep:
            Path(tmp).unlink(missing_ok=True)
        return tmp

    def set_lang(self, own=None):
        """Langue des réponses : `own`, le choix du compte, sinon celui fait sur la page
        d'accueil, sinon le réglage de Lyrathek, sinon celle du navigateur."""
        picked = re.search(r"(?:^|;\s*)lyra_lang=(\w\w)", self.headers.get("Cookie") or "")
        i18n.set_lang(own or (picked and picked[1]) or config.LANGUAGE
                      or i18n.from_header(self.headers.get("Accept-Language")))

    # -- la réponse
    def guard(self, do):
        """Toute demande reçoit une réponse, même refusée ou quand le code échoue."""
        try:
            try:
                do()
            except ValueError as e:
                if self.answering:
                    raise
                self.send(400, {"error": str(e)})
            except Exception:
                if self.answering:
                    raise
                traceback.print_exc()
                self.send(500, {"error": tr("erreur serveur")})
        except OSError:                          # la personne est partie avant la fin
            self.close_connection = True

    def end_headers(self):
        self.answering = True
        self.connection.settimeout(None)         # un lecteur en pause ne lit plus rien : on l'attend
        super().end_headers()

    def send(self, code, body, ctype="application/json; charset=utf-8", headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in {**self.HEADERS, "Cache-Control": "no-store", **(headers or {})}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def cookie(self, name, value, max_age):
        """En-tête Set-Cookie. « Secure » seulement si la page est en HTTPS : sinon
        le navigateur le refuserait sur http://<adresse locale>:8095."""
        https = (self.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip() == "https" \
            or '"https"' in (self.headers.get("CF-Visitor") or "")
        return (f"{name}={value}; Path=/; Max-Age={max_age}; HttpOnly; "
                f"{'Secure; ' if https else ''}SameSite=Lax")
