"""Toutes les adresses du site : pour chacune, la fonction qui répond et qui a le droit de l'appeler.

Une fonction reçoit `site` (la demande en cours, voir handler.py) et `user` (le compte connecté, ou
None), et répond avec site.send(). En POST, une ValueError devient une erreur 400 avec son texte.
Les droits sont vérifiés par app.py avant l'appel : rien à refaire dans la fonction.
"""
from typing import Callable, NamedTuple

from . import (admin_api, artists_api, auth_api, feed_api, pages, player_api, playlists_api, previews_api,
               requests_api, stats_api)


class Route(NamedTuple):
    method: str
    path: str                   # finit par « / » : vaut pour tout ce qui suit (sauf la page d'accueil)
    do: Callable
    signed_in: bool = True      # demande une connexion (sinon 401)
    admin: bool = False         # réservée aux administrateurs (sinon 403)
    form: bool = True           # POST : exige l'en-tête X-Lyra, qu'un autre site ne peut pas envoyer


ROUTES = [
    # Sans connexion
    Route("GET", "/", pages.home, signed_in=False),
    Route("GET", "/index.html", pages.home, signed_in=False),
    Route("GET", "/manifest.webmanifest", pages.manifest, signed_in=False),
    Route("GET", "/icon.svg", pages.icon_svg, signed_in=False),
    Route("GET", "/icon-192.png", pages.icon_192, signed_in=False),
    Route("GET", "/icon-512.png", pages.icon_512, signed_in=False),
    Route("GET", "/partage", pages.share_target, signed_in=False),
    Route("GET", "/api/status", pages.status, signed_in=False),
    Route("GET", "/api/me", auth_api.me, signed_in=False),
    Route("POST", "/api/login", auth_api.login, signed_in=False),
    Route("POST", "/api/signup", auth_api.signup, signed_in=False),
    Route("POST", "/api/logout", auth_api.logout, signed_in=False),
    Route("POST", "/api/share", requests_api.share, signed_in=False, form=False),       # a sa propre clé

    # Le compte
    Route("POST", "/api/prefs", auth_api.prefs),
    Route("GET", "/api/key", auth_api.key),
    Route("POST", "/api/key", auth_api.renew_key),

    # Demander un morceau
    Route("GET", "/api/suggest", requests_api.suggest),
    Route("POST", "/api/send", requests_api.send),
    Route("POST", "/api/listen", requests_api.listen),
    Route("POST", "/api/upload", requests_api.upload),
    Route("POST", "/api/pick", requests_api.pick),

    # Le fil de messages et les ajouts
    Route("GET", "/api/feed", feed_api.feed),
    Route("GET", "/api/recent", feed_api.recent),
    Route("POST", "/api/action", feed_api.action),
    Route("POST", "/api/correct", feed_api.correct),
    Route("POST", "/api/undo", feed_api.undo),
    Route("GET", "/api/preview", previews_api.preview),
    Route("POST", "/api/warm", previews_api.warm),

    # Artistes
    Route("POST", "/api/artist", artists_api.card),
    Route("POST", "/api/artists/follow", artists_api.follow),
    Route("POST", "/api/artists/unfollow", artists_api.unfollow),
    Route("POST", "/api/artists/cap", artists_api.set_cap),
    Route("POST", "/api/artists/check", artists_api.check),

    # Playlists
    Route("GET", "/api/playlists", playlists_api.playlists),
    Route("POST", "/api/playlists/public", playlists_api.set_public),
    Route("POST", "/api/playlists/share", playlists_api.share),
    Route("POST", "/api/playlists/discover", playlists_api.discover),
    Route("POST", "/api/playlists/sync", playlists_api.sync),
    Route("POST", "/api/playlists/unfollow", playlists_api.unfollow),

    # Écouter
    Route("GET", "/api/music/", player_api.music),
    Route("POST", "/api/music/star", player_api.star),
    Route("POST", "/api/music/heard", player_api.heard),
    Route("GET", "/api/stats", stats_api.view),
    Route("POST", "/api/stats/public", stats_api.set_public),

    # Administration
    Route("GET", "/api/admin", admin_api.overview, admin=True),
    Route("POST", "/api/admin/users/delete", admin_api.delete_user, admin=True),
    Route("GET", "/api/admin/invites", admin_api.invites, admin=True),
    Route("POST", "/api/admin/invites", admin_api.new_invite, admin=True),
    Route("POST", "/api/admin/invites/revoke", admin_api.revoke_invite, admin=True),
    Route("GET", "/api/admin/origins", admin_api.origins, admin=True),
    Route("POST", "/api/admin/origins", admin_api.set_origin, admin=True),
    Route("POST", "/api/admin/downloads", admin_api.downloads, admin=True),
    Route("POST", "/api/admin/downloads/test", admin_api.test_download, admin=True),
    Route("POST", "/api/admin/updates", admin_api.auto_updates, admin=True),
    Route("POST", "/api/admin/updates/check", admin_api.check_updates, admin=True),
    Route("POST", "/api/admin/updates/now", admin_api.update_now, admin=True),
    Route("GET", "/api/admin/backup", admin_api.get_backup, admin=True),
    Route("POST", "/api/admin/backup", admin_api.new_backup, admin=True),
    Route("POST", "/api/admin/restore", admin_api.restore, admin=True),
    Route("GET", "/api/admin/style", admin_api.style_view, admin=True),
    Route("POST", "/api/admin/style", admin_api.style_switch, admin=True),
    Route("GET", "/api/admin/tags", admin_api.tags_view, admin=True),
    Route("POST", "/api/admin/tags", admin_api.tags_do, admin=True),
    Route("POST", "/api/admin/fete", admin_api.holiday, admin=True),
]
_EXACT = {(r.method, r.path): r for r in ROUTES}
_UNDER = [r for r in ROUTES if r.path.endswith("/") and r.path != "/"]


def find(method, path):
    """La route de cette adresse, ou None."""
    return _EXACT.get((method, path)) or next(
        (r for r in _UNDER if r.method == method and path.startswith(r.path)), None)
