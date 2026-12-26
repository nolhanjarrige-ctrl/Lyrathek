"""Les pages et leurs fichiers : le dossier site/, servi sans étape de construction.

Tout est lu au démarrage et reste en mémoire : seuls ces fichiers-là peuvent être
demandés, et une mise à jour qui remplace le dossier pendant que Lyrathek tourne
ne mélange pas deux versions. L'adresse contient l'empreinte de l'ensemble,
/f/<empreinte>/js/main.js : le navigateur garde les fichiers pour toujours, et la
page suivante, qui n'est jamais gardée, lui donne les nouvelles adresses. Un module
d'une autre version n'existe pas : la page se recharge alors (site/recover.html).

LYRA_DEV=1 relit le dossier à chaque ouverture de page, pour modifier le site sans
redémarrer.
"""
import hashlib
import os
import re
from pathlib import Path

from . import i18n

_SITE = Path(__file__).resolve().parent / "site"
_TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
          ".json": "application/json", ".svg": "image/svg+xml", ".woff2": "font/woff2"}
# Adresses sans empreinte : celles des polices dans fonts.css, et des pages d'anciennes versions
_FIXED = {"/f/inter-latin.woff2": "fonts/inter-latin.woff2",
          "/f/inter-latin-ext.woff2": "fonts/inter-latin-ext.woff2",
          "/f/fonts.css": "css/fonts.css",
          "/f/world.json": "data/world.json",
          "/f/qrcode.js": "vendor/qrcode.min.js"}
_DEV = os.environ.get("LYRA_DEV") == "1"


def _read():
    """({adresse: réponse}, {nom: page}) d'après le dossier."""
    found = {p.relative_to(_SITE).as_posix(): p.read_bytes()
             for p in sorted(_SITE.rglob("*")) if p.is_file() and not p.name.startswith(".")}
    mark = hashlib.sha256()
    for name, data in found.items():
        mark.update(f"{name}\0{len(data)}\0".encode() + data)
    base = f"/f/{mark.hexdigest()[:12]}"

    def answer(name, cache):
        return found[name], _TYPES[Path(name).suffix], {"Cache-Control": f"public, max-age={cache}"}
    served = {f"{base}/{name}": answer(name, "31536000, immutable")
              for name in found if Path(name).suffix in _TYPES}
    served |= {path: answer(name, "604800") for path, name in _FIXED.items()}

    # Sans cela, le navigateur découvrirait les modules l'un après l'autre
    preload = "".join(f'<link rel="modulepreload" href="{base}/{name}">\n' for name in found
                      if name.startswith("js/") and not name.startswith("js/setup/"))

    def fill(name):
        text = re.sub(r"\{\{include (.+?)\}\}", lambda m: found[m[1]].decode("utf-8").rstrip(),
                      found[name].decode("utf-8"))
        return text.replace("{{PRELOAD}}\n", preload).replace("{{FILES}}", base)
    return served, {name: fill(name) for name in ("index.html", "setup.html")}


_served, _pages = _read()


def page(name):
    """Une page de site/ dans la langue en cours."""
    global _served, _pages
    if _DEV:
        _served, _pages = _read()
    return i18n.page(_pages[name])


def find(path):
    """(contenu, type, en-têtes) du fichier servi à cette adresse, ou None."""
    return _served.get(path)
