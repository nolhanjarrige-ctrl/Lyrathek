"""Le morceau est-il déjà là ? Cet artiste est-il connu ? (Navidrome, historique, ListenBrainz)"""
import json
import re
import time
import urllib.parse
import urllib.request

from .. import __version__, config, navidrome
from ..i18n import tr
from . import history
from .smart_search import norm

TASTE_TTL = 6 * 3600                 # rafraîchissement des artistes connus

RECENT_OWNED = 2 * 86400


def owned_word(own):
    return (tr("Déjà demandé récemment (il arrive dans l'application)")
            if own and own.get("recent") else tr("Déjà dans Lyrathek"))


def already_owned(artist, title, recent=True):
    """Le morceau est-il déjà dans Lyrathek ? Titre identique (normalisé) ET artiste
    principal présent. « selfish girl (extended) » ≠ « selfish girl »."""
    if not title:
        return None
    want_t = norm(title)
    want_a = norm(re.split(r"\s*(?:,|&| feat\.? | ft\.? | x )\s*", artist or "")[0])
    # Ajouté il y a moins de 2 jours mais pas encore indexé par Navidrome :
    # c'est aussi « déjà là » (sinon une 2e demande crée un doublon « (1) »).
    if recent:
        for e in reversed(history.load_added()):
            if time.time() - e.get("ts", 0) > RECENT_OWNED:
                break
            if (not e.get("undone") and norm(e.get("title")) == want_t
                    and (not want_a or want_a in norm(e.get("artist")))):
                return {"artist": e.get("artist"), "title": e.get("title"),
                        "recent": True}
    try:
        res = navidrome.call("search3", query=title, songCount=25,
                             artistCount=0, albumCount=0)
    except Exception as e:
        print(f"[nd] recherche impossible : {e}", flush=True)
        return None
    for song in (res.get("searchResult3") or {}).get("song") or []:
        if norm(song.get("title")) != want_t:
            continue
        if not want_a or want_a in norm(song.get("artist")):
            return song
    return None


_TASTE = {"ts": 0.0, "lib": set(), "lb": set()}


def _refresh_taste():
    if time.time() - _TASTE["ts"] < TASTE_TTL:
        return
    _TASTE["ts"] = time.time()
    try:
        idx = (navidrome.call("getArtists").get("artists") or {}).get("index") or []
        _TASTE["lib"] = {norm(a.get("name")) for i in idx
                         for a in (i.get("artist") or [])}
    except Exception as e:
        print(f"[goûts] Navidrome : {e}", flush=True)
    if config.LISTENBRAINZ_USER:
        try:
            url = (f"https://api.listenbrainz.org/1/stats/user/"
                   f"{urllib.parse.quote(config.LISTENBRAINZ_USER)}/artists?count=100&range=all_time")
            req = urllib.request.Request(url, headers={"User-Agent": f"Lyrathek/{__version__}"})
            with urllib.request.urlopen(req, timeout=15) as r:
                body = r.read().decode("utf-8")
            arts = (json.loads(body).get("payload") or {}).get("artists") or [] if body else []
            _TASTE["lb"] = {norm(a.get("artist_name")) for a in arts}
        except Exception as e:
            print(f"[goûts] ListenBrainz : {e}", flush=True)
    print(f"[goûts] {len(_TASTE['lib'])} artistes en biblio, "
          f"{len(_TASTE['lb'])} dans tes écoutes", flush=True)


def taste_kind(artists):
    """'lb' = artiste dans tes écoutes ListenBrainz, 'lib' = seulement dans ta
    biblio, None sinon."""
    _refresh_taste()
    names = {norm(a) for a in re.split(r"\s*,\s*", artists or "") if a}
    if names & _TASTE["lb"]:
        return "lb"
    if names & _TASTE["lib"]:
        return "lib"
    return None


def taste_bonus(artists):
    """+0.05 si artiste dans tes écoutes ListenBrainz, +0.03 s'il est dans ta
    biblio, 0 sinon. Sert à départager, jamais à rendre « sûr »."""
    _refresh_taste()
    names = {norm(a) for a in re.split(r"\s*,\s*", artists or "") if a}
    if names & _TASTE["lb"]:
        return 0.05
    if names & _TASTE["lib"]:
        return 0.03
    return 0.0
