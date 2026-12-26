"""Mettre à jour les playlists automatiques d'un compte."""
from ..i18n import tr
from ..music import playlist_auto
from . import user_library
from .store import AUTOPL, FEED


def auto_playlists(user):
    """Les 4 playlists automatiques du compte, recalculées."""
    songs = user_library.lib_songs(user)
    res = playlist_auto.compute_auto(songs, user)
    mine = AUTOPL.data.setdefault(user, {})
    existing = user_library.user_playlists(user)
    made = []
    for key, name, comment in playlist_auto.AUTO:
        ids = res.get(key) or []
        pid = mine.get(key)
        if pid == "off":
            continue
        if pid and pid not in existing:          # supprimée dans l'appli : on respecte
            mine[key] = "off"
            continue
        if not pid:
            if len(ids) < playlist_auto.AUTO_MIN:
                continue                         # pas assez d'écoutes pour l'instant
            name = tr(name)
            pid, _ = user_library.make_playlist(
                user, name, tr(comment) + tr(" Mise à jour chaque nuit par Lyrathek."))
            mine[key] = pid
            made.append(name)
        user_library.set_playlist(user, pid, ids)
    with AUTOPL.lock:
        AUTOPL.save()
    if made:
        FEED.add(user, tr("✨ Nouvelles playlists automatiques dans l'appli : ")
                       + ", ".join(made) + tr(". Elles se mettent à jour chaque nuit "
                                              "d'après tes écoutes."))
