"""Mises à jour de Lyrathek : ce que montre l'onglet Admin.

Le site n'installe rien lui-même, il n'en a pas le droit. Il écrit le réglage
LYRA_AUTO_UPDATE, ou dépose une demande à côté du fichier de réglages. Le programme
de mise à jour (install/lyra auto-update, ou docker/updater.sh) les lit, n'installe que
la dernière version publiée, et note le résultat dans le fichier LYRA_UPDATER.
"""
import json
import re
import urllib.error
import urllib.request

from . import __version__, config

RELEASES = "https://github.com/nolhanjarrige-ctrl/Lyrathek/releases"
REQUEST = config.CONFIG_FILE.with_name("update-request")


def _numbers(version):
    return tuple(int(x) for x in re.findall(r"\d+", version))


def newer(version):
    return bool(version) and _numbers(version) > _numbers(__version__)


def view():
    """`can` : un programme de mise à jour est là. `last` : ce qu'il a fait."""
    last = None
    can = bool(config.UPDATER) and config.UPDATER.is_file()
    if can:
        try:
            last = json.loads(config.UPDATER.read_text(encoding="utf-8")) or None
        except (OSError, ValueError):
            pass
    return {"version": __version__, "can": can, "on": config.AUTO_UPDATE,
            "locked": config.fixed("LYRA_AUTO_UPDATE"), "last": last,
            "asked": REQUEST.exists(), "notes": RELEASES}


def latest():
    """Numéro de la dernière version publiée : GitHub renvoie vers la page de celle-ci."""
    req = urllib.request.Request(f"{RELEASES}/latest", method="HEAD")
    with urllib.request.urlopen(req, timeout=15) as r:
        m = re.search(r"/tag/v(\d+(?:\.\d+)+)$", r.url)
    if not m:
        raise OSError(f"adresse inattendue : {r.url}")
    return m[1]


def ready(version):
    """Ses fichiers sont-ils déjà là ? GitHub les fabrique dans les minutes qui suivent la publication."""
    url = f"{RELEASES}/download/v{version}/SHA256SUMS"
    try:
        with urllib.request.urlopen(url, timeout=15):
            return True
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return False
        raise


def ask():
    REQUEST.touch()
