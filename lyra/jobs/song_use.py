"""Quelqu'un se sert-il de ce morceau ? À demander avant de retirer une découverte."""
from datetime import datetime

from .. import config, navidrome
from . import user_library
from .store import AUTOPL, DISC, FETES, FOLLOW, TOKENS


class SongUse:
    """Les réponses de Navidrome, demandées une seule fois pour tout un ménage."""
    def __init__(self):
        self._lists = None

    def check(self, sid, since):
        """True : écouté, aimé, noté, ou mis dans une playlist par quelqu'un. False : par
        personne. None : impossible à savoir, donc à garder. `since` : heure de son ajout."""
        if any(sid in (f.get("ids") or {}).values() for f in list(FOLLOW.data.values()) if not f.get("off")):
            return True
        try:
            if self._lists is None:
                self._lists = _in_playlists(), _others()
            (mine, ours), others = self._lists
            if sid in mine:
                return True
            songs = [user_library.user_call(u, "getSong", id=sid) for u in list(TOKENS.data)]
            songs.append(navidrome.call("getSong", id=sid))
        except Exception as e:
            print(f"[découvertes] {sid} gardé dans le doute : {e}", flush=True)
            return None
        if any(int(s.get("playCount") or 0) > 0 or s.get("starred") or s.get("userRating")
               for s in (r.get("song") or {} for r in songs)):
            return True
        # Un compte qui ne s'est pas connecté au site : on ne voit pas ses écoutes, seulement s'il est venu depuis
        return None if sid in ours or any(seen >= since for seen in others) else False


def _in_playlists():
    """(morceaux des playlists faites par les gens, morceaux des autres playlists de Lyrathek)."""
    ignored = {d.get("pid") for d in list(DISC.data.values())}
    auto = {pid for mine in list(AUTOPL.data.values()) for pid in (mine or {}).values()}
    auto |= {st.get("pid") for st in list(FETES.data.values())}
    mine, ours = set(), set()
    for p in navidrome.native("GET", "/api/playlist?_start=0&_end=100000") or []:
        if p["id"] not in ignored:
            tracks = navidrome.native("GET", f"/api/playlist/{p['id']}/tracks?_start=0&_end=100000") or []
            (ours if p["id"] in auto else mine).update(t.get("mediaFileId") for t in tracks)
    return mine, ours


def _others():
    """Dernière venue des comptes dont le site n'a pas le jeton."""
    known = {*TOKENS.data, config.NAVIDROME_USER.lower()}
    return [_when(u) for u in navidrome.native("GET", "/api/user?_start=0&_end=100000")
            if u["userName"].lower() not in known]


def _when(account):
    if account.get("lastAccessAt", "") is None:              # null : jamais venu
        return 0
    try:
        return datetime.fromisoformat(account["lastAccessAt"].replace("Z", "+00:00")).timestamp()
    except (KeyError, ValueError):                           # illisible : peut-être à l'instant
        return float("inf")
