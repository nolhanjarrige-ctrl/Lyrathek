"""La page du site et ce qui l'accompagne : icônes, installation sur le téléphone, menu Partager, état."""
import html
import re
import urllib.parse
from pathlib import Path

from .. import __version__, config, i18n, navidrome
from ..i18n import tr
from ..music import library
from . import icon

PAGE = Path(__file__).resolve().parent.parent / "web.html"

MANIFEST = {
    "id": "/", "name": "Lyrathek", "short_name": "Lyrathek",
    "start_url": "/", "display": "standalone", "lang": "fr",
    "background_color": "#121315", "theme_color": "#121315",
    "icons": [{"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml"},
              {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"},
              {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png"},
              {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png",
               "purpose": "maskable"}],
    # Android (site installé) : « Lyrathek » apparaît dans le menu Partager
    "share_target": {"action": "/partage", "method": "GET",
                     "params": {"title": "title", "text": "text", "url": "url"}},
}


def home(site, user):
    try:
        return site.send(200, i18n.page(PAGE.read_text(encoding="utf-8"))
                         .replace("{{LISTEN_URL}}", html.escape(config.LISTEN_URL))
                         .replace("{{PLAYER_URL}}", html.escape(config.PLAYER_URL)),
                         "text/html; charset=utf-8")
    except FileNotFoundError:
        return site.send(500, "web.html manquant", "text/plain; charset=utf-8")


def manifest(site, user):
    return site.send(200, {**MANIFEST, "lang": i18n.lang()}, "application/manifest+json")


def icon_svg(site, user):
    return site.send(200, icon.ICON, "image/svg+xml")


def icon_192(site, user):
    return site.send(200, icon.icon_png(192), "image/png")


def icon_512(site, user):
    return site.send(200, icon.icon_png(512), "image/png")


def share_text(q):
    """Paramètres du menu Partager -> texte à demander (le lien d'abord)."""
    url, text, title = ((q.get(k) or "").strip() for k in ("url", "text", "title"))
    if url:
        return url
    if re.search(r"https?://", text):
        return text
    return text or title


def share_target(site, user):
    """Menu Partager d'Android -> la page d'accueil, qui envoie la demande."""
    text = share_text(site.params())[:500]
    where = "/?partage=" + urllib.parse.quote(text) if text else "/"
    return site.send(303, "", "text/plain; charset=utf-8", {"Location": where})


def status(site, user):
    """Pour la supervision, sans compte : 200 si tout répond, 503 sinon.
    Ne dit rien de la bibliothèque ni des comptes."""
    up, music = navidrome.answers(), not library.missing()
    ok = up and music
    return site.send(200 if ok else 503, {"status": "ok" if ok else "error", "navidrome": up,
                                          "music": music, "version": __version__})


def wrong_address(site, path):
    """Une application de musique réglée sur l'adresse du site au lieu de celle de
    Navidrome : le lui dire, plutôt qu'un simple « échec de connexion »."""
    if path != "/auth/login" and not path.startswith("/rest/"):
        return False
    if site.command == "POST":                   # lu, sinon la réponse se perd
        site.rfile.read(min(int(site.headers.get("Content-Length") or 0), 64 * 1024))
    text = tr("Cette adresse est celle du site Lyrathek. Pour l'application, utilise celle de "
              "l'onglet Écouter : {url}", url=config.LISTEN_URL or "Navidrome")
    if path == "/auth/login":
        site.send(404, {"error": text})
    elif site.params().get("f", "xml").startswith("json"):
        site.send(200, {"subsonic-response": {"status": "failed", "version": "1.16.1",
                                              "error": {"code": 0, "message": text}}})
    else:
        site.send(200, '<?xml version="1.0" encoding="UTF-8"?>\n<subsonic-response '
                  'xmlns="http://subsonic.org/restapi" status="failed" version="1.16.1">'
                  f'<error code="0" message="{html.escape(text)}"/></subsonic-response>',
                  "text/xml; charset=utf-8")
    return True
