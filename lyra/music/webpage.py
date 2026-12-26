"""Lire une page web publique et les données JSON qu'elle contient."""
import ipaddress
import socket
import urllib.parse
import urllib.request

from ..i18n import tr


def find_key(obj, key):
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            r = find_key(v, key)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_key(v, key)
            if r is not None:
                return r
    return None


def check_public(url):
    """Refuse un lien vers le réseau du serveur : une personne invitée pourrait sinon lui
    faire lire une box ou un service interne. Un nom inconnu passe : rien n'y répondra,
    et derrière un proxy c'est lui qui le connaît."""
    try:
        host = urllib.parse.urlsplit(url).hostname or ""
        found = {x[4][0].split("%")[0] for x in socket.getaddrinfo(host, None)} if host else {"127.0.0.1"}
    except OSError:
        return
    except ValueError:                           # adresse mal formée
        found = {"127.0.0.1"}
    for x in found:
        ip = ipaddress.ip_address(x)
        if not (getattr(ip, "ipv4_mapped", None) or ip).is_global:
            raise RuntimeError(tr("ce lien ne mène pas à un site public"))


UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")


def get(url, timeout=25, accept=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                               "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
                                               **({"Accept": accept} if accept else {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")
