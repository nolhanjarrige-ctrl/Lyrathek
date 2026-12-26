"""La bibliothèque et les playlists de Navidrome, au nom d'un compte (son jeton est dans TOKENS)."""
import json
import urllib.parse
import urllib.request

from .. import config
from ..i18n import tr
from .store import TOKENS


def user_url(user, endpoint, **params):
    """Adresse d'un appel Subsonic AU NOM du compte (jeton gardé à la connexion)."""
    tok = TOKENS.data.get(user)
    if not tok:
        raise PermissionError(tr("pas de jeton (reconnexion nécessaire)"))
    q = {"u": user, "t": tok["t"], "s": tok["s"], "v": "1.16.1",
         "c": "lyra-web", "f": "json"}
    # plusieurs songIdToAdd possibles -> liste de tuples
    items = list(q.items())
    for k, v in params.items():
        for x in (v if isinstance(v, (list, tuple)) else [v]):
            items.append((k, x))
    return f"{config.NAVIDROME_URL}/rest/{endpoint}?{urllib.parse.urlencode(items)}"


def user_call(user, endpoint, **params):
    with urllib.request.urlopen(user_url(user, endpoint, **params), timeout=20) as r:
        res = json.loads(r.read().decode("utf-8"))["subsonic-response"]
    if res.get("status") != "ok":
        err = res.get("error") or {}
        if err.get("code") in (40, 41):         # mot de passe changé
            with TOKENS.lock:
                TOKENS.data.pop(user, None)
                TOKENS.save()
        raise RuntimeError(f"Navidrome : {err}")
    return res


def owns(user, playlist):
    """Cette playlist est-elle à ce compte ? Navidrome garde les majuscules de l'identifiant
    (« Marie ») ; le site le met en minuscules à la connexion."""
    return (playlist.get("owner") or user).lower() == user.lower()


def playlist_id(user):
    """Id de la playlist « Mes demandes » du compte (créée au besoin)."""
    res = user_call(user, "getPlaylists")
    for pl in (res.get("playlists") or {}).get("playlist") or []:
        if pl.get("name") == config.PLAYLIST_NAME and owns(user, pl):
            return pl["id"]
    res = user_call(user, "createPlaylist", name=config.PLAYLIST_NAME)
    pid = (res.get("playlist") or {}).get("id")
    if not pid:                                  # anciennes versions
        return playlist_id(user)
    try:
        user_call(user, "updatePlaylist", playlistId=pid,
                  comment=tr("Les morceaux demandés à Lyrathek"))
    except Exception:
        pass
    return pid


def lib_songs(user):
    """Tous les morceaux de la bibliothèque, vus par le compte (écoutes à lui)."""
    out, off = [], 0
    while True:
        res = user_call(user, "search3", query="", songCount=500, songOffset=off,
                        artistCount=0, albumCount=0)
        page = (res.get("searchResult3") or {}).get("song") or []
        out.extend(page)
        if len(page) < 500:
            return out
        off += 500


def user_playlists(user):
    res = user_call(user, "getPlaylists")
    return {p["id"]: p for p in (res.get("playlists") or {}).get("playlist") or []
            if owns(user, p)}


def make_playlist(user, name, comment):
    existing = {p.get("name") for p in user_playlists(user).values()}
    final, n = name, 2
    while final in existing:                   # ne jamais écraser une playlist à soi
        final, n = f"{name} ({n})", n + 1
    res = user_call(user, "createPlaylist", name=final)
    pid = (res.get("playlist") or {}).get("id")
    if not pid:
        pid = next((i for i, p in user_playlists(user).items() if p.get("name") == final), None)
    if pid and comment:
        try:
            user_call(user, "updatePlaylist", playlistId=pid, comment=comment)
        except Exception:
            pass
    return pid, final


def set_playlist(user, pid, ids):
    """Remplace le contenu de la playlist (dans l'ordre donné)."""
    if ids:
        user_call(user, "createPlaylist", playlistId=pid, songId=list(ids))
        return
    # Sans morceau, createPlaylist ne change rien : on les retire un par un
    n = len((user_call(user, "getPlaylist", id=pid).get("playlist") or {}).get("entry") or [])
    if n:
        user_call(user, "updatePlaylist", playlistId=pid, songIndexToRemove=list(range(n)))
