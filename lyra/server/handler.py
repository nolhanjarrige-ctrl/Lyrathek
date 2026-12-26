"""La base des deux serveurs HTTP (le site et l'assistant de démarrage) : lire une demande, répondre."""
import ipaddress
import json
import os
import re
import tempfile
import urllib.parse
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from .. import config, i18n
from ..i18n import tr


class BaseHandler(BaseHTTPRequestHandler):
    server_version = "LyraWeb"
    HEADERS = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}      # de chaque réponse

    # -- la demande
    def client_ip(self):
        """Adresse du visiteur. Les en-têtes de relais ne comptent que si la
        connexion vient d'un relais de confiance (LYRA_TRUSTED_PROXIES)."""
        remote = self.client_address[0]
        try:
            addr = ipaddress.ip_address(remote)
        except ValueError:
            return remote
        addr = getattr(addr, "ipv4_mapped", None) or addr   # ::ffff:a.b.c.d
        if not any(addr in n for n in config.TRUSTED_PROXIES):
            return remote
        cf = (self.headers.get("CF-Connecting-IP") or "").strip()
        if cf:
            return cf
        # Chaque relais AJOUTE à la fin : la dernière valeur est celle écrite
        # par le relais de confiance, les précédentes peuvent être inventées.
        xff = [x.strip() for x in self.headers.get("X-Forwarded-For", "").split(",")
               if x.strip()]
        return xff[-1] if xff else remote

    def params(self):
        """Paramètres de l'adresse : {nom: première valeur}."""
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        return {k: v[0] for k, v in q.items()}

    def json_body(self, limit=64 * 1024):
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise ValueError(tr("trop gros"))
        return json.loads(self.rfile.read(n) or b"{}")

    def receive_file(self, n, ext, keep=True):
        """Corps de la requête -> fichier temporaire. Un envoi coupé est refusé."""
        fd, tmp = tempfile.mkstemp(prefix="web_", suffix=ext, dir=str(config.TMP_DIR))
        left = n
        with os.fdopen(fd, "wb") as f:
            while left > 0:
                chunk = self.rfile.read(min(65536, left))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        if left or not keep:
            Path(tmp).unlink(missing_ok=True)
        if left:
            raise ValueError(tr("L'envoi a été coupé. Réessaie."))
        return tmp

    def set_lang(self, own=None):
        """Langue des réponses : `own`, le choix du compte, sinon celui fait sur la page
        d'accueil, sinon le réglage de Lyrathek, sinon celle du navigateur."""
        picked = re.search(r"(?:^|;\s*)lyra_lang=(\w\w)", self.headers.get("Cookie") or "")
        i18n.set_lang(own or (picked and picked[1]) or config.LANGUAGE
                      or i18n.from_header(self.headers.get("Accept-Language")))

    # -- la réponse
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
