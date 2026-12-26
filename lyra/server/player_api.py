"""Le lecteur du site : ses vues, le son et les pochettes, demandés à Navidrome au nom du compte."""
import functools
import http.client
import shutil
import urllib.error
import urllib.request

from ..i18n import tr
from ..jobs import user_library
from ..jobs.store import TOKENS
from . import player_views


def _music_error(site, user, e):
    if user not in TOKENS.data:                  # jamais eu, ou mot de passe changé
        return site.send(409, {"error": tr("Reconnecte-toi une fois pour écouter ta musique ici."),
                               "relogin": True})
    print(f"[lecteur] {user} : {str(e)[:200]}", flush=True)
    return site.send(502, {"error": tr("Navidrome ne répond pas, ou ne trouve plus ce morceau.")})


def music(site, user):
    """Le lecteur : une vue de la bibliothèque, une pochette ou le son d'un morceau."""
    kind = urllib.parse.urlparse(site.path).path.removeprefix("/api/music/")
    q = {k: v[:200] for k, v in site.params().items()}
    try:
        if view := player_views.VIEWS.get(kind):
            return site.send(200, view(functools.partial(user_library.user_call, user), q))
        if kind not in ("stream", "cover"):
            return site.send(404, {"error": tr("introuvable")})
        endpoint, params = player_views.media(kind, q)
        req = urllib.request.Request(user_library.user_url(user, endpoint, **params), headers={
            k: site.headers[k] for k in ("Range", "If-Range") if site.headers.get(k)})
        up = urllib.request.urlopen(req, timeout=60)
    except (KeyError, ValueError):
        return site.send(400, {"error": tr("introuvable")})
    except urllib.error.HTTPError as e:
        if e.code != 416:
            return _music_error(site, user, e)
        up = e                                   # fin du morceau déjà atteinte
    except (OSError, RuntimeError) as e:
        return _music_error(site, user, e)
    with up:
        ctype = up.headers.get("Content-Type") or ""
        wanted = ("image/",) if kind == "cover" else ("audio/", "video/", "application/ogg")
        if up.status != 416 and (not ctype.startswith(wanted) or "svg" in ctype):
            return _music_error(site, user, RuntimeError(up.read(300).decode("utf-8", "replace")))
        site.send_response(up.status)
        for k in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges", "ETag", "Last-Modified"):
            if up.headers.get(k):
                site.send_header(k, up.headers[k])
        site.send_header("X-Content-Type-Options", "nosniff")
        site.send_header("Cache-Control", "private, max-age=" + ("604800" if kind == "cover" else "3600"))
        site.end_headers()
        try:
            shutil.copyfileobj(up, site.wfile, 64 * 1024)
        except (OSError, http.client.HTTPException):
            site.close_connection = True         # morceau passé, page fermée


def _tell(site, user, act):
    b = site.json_body()
    try:
        act(functools.partial(user_library.user_call, user), str(b.get("id") or "")[:100], bool(b.get("on")))
    except (OSError, RuntimeError) as e:
        return _music_error(site, user, e)
    return site.send(200, {"ok": True})


def star(site, user):
    return _tell(site, user, player_views.star)


def heard(site, user):
    return _tell(site, user, player_views.heard)
