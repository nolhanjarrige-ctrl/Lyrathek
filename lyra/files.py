"""Polices, carte du monde et script de QR code, servis par Lyrathek : aucune page n'en demande à un autre site."""
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_FILES = {"/f/inter-latin.woff2": ("fonts/inter-latin.woff2", "font/woff2"),
          "/f/inter-latin-ext.woff2": ("fonts/inter-latin-ext.woff2", "font/woff2"),
          "/f/fraunces.ttf": ("fonts/Fraunces-SemiBold.ttf", "font/ttf"),
          "/f/fonts.css": ("static/fonts.css", "text/css; charset=utf-8"),
          "/f/world.json": ("static/world.json", "application/json"),
          "/f/qrcode.js": ("static/qrcode.min.js", "text/javascript; charset=utf-8")}


def find(path):
    """(contenu, type, en-têtes) du fichier servi à cette adresse, ou None."""
    if path not in _FILES:
        return None
    name, ctype = _FILES[path]
    return (_HERE / name).read_bytes(), ctype, {"Cache-Control": "public, max-age=604800"}
