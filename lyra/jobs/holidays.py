"""Playlists de fêtes, communes et publiques (dates et mots-clés : music/holiday_calendar.py)."""
import time

from .. import config, i18n
from ..i18n import tr
from ..music import holiday_calendar, matching, webpage
from ..music.matching import track_key
from . import covers, playlists_follow, user_library
from .store import FEED, FETES, TOKENS, lang_of
from .work import enqueue, enqueue_lot, job


def fete_owner():
    """Compte Navidrome qui porte les playlists de fêtes (rendues publiques)."""
    for u in [config.HOLIDAY_OWNER, config.NAVIDROME_USER.lower()] + sorted(config.ADMINS):
        if u and u in TOKENS.data:
            return u
    return None


@job
def job_fete(owner, key, tag, manual=False):
    """Crée (au besoin) et remplit la playlist de la fête : morceaux de Lyrathek qui
    vont avec + une dizaine de découvertes téléchargées (une fois par an)."""
    f = holiday_calendar.BY_KEY[key]
    st = FETES.data.get(key) or {}
    if st.get("tag") != tag:                     # nouvelle année : on repart de zéro
        st = {"tag": tag, "pid": None, "final": {}, "tried": {}, "owner": owner}
    FETES.data[key] = st
    songs = user_library.lib_songs(owner)
    fresh = False
    if not st.get("pid") or st["pid"] not in user_library.user_playlists(owner):
        st["pid"], _ = user_library.make_playlist(
            owner, tr(f["name"]),
            tr("Playlist commune {msg}, préparée par Lyrathek. Elle "
               "disparaît quelques jours après.",
               msg=tr(f['msg'])))
        st["owner"], fresh = owner, True
        try:
            user_library.user_call(owner, "updatePlaylist", playlistId=st["pid"], public="true")
        except Exception as e:
            print(f"[fêtes] {key} : pas rendue publique ({e})", flush=True)
    with FETES.lock:
        FETES.save()
    fete_fill(key, songs)
    covers.cover_one(st["pid"], key, owner=owner, badge=tag)
    if not st.get("dl_done"):
        try:
            library = matching.Library(songs)
            owned = lambda a, t: matching.best_match(a, t, library) is not None
            cands = holiday_calendar.deezer_candidates(f, webpage.get, owned)
        except Exception as e:
            print(f"[fêtes] Deezer {key} : {e} (je réessaie la nuit prochaine)", flush=True)
            cands = None
        tracks = [(c["artist"], c["title"]) for c in cands or []
                  if track_key(c["artist"], c["title"]) not in st["tried"]][:holiday_calendar.DL_MAX]
        if tracks:
            if manual:
                FEED.add(owner, tr("{name} : je télécharge {n} découverte(s)…",
                                   name=tr(f['name']), n=len(tracks)))
            playlists_follow.download_missing(owner, tracks, st, holiday_calendar.DL_MAX, tr(f["name"]))
        st["dl_done"] = cands is not None
        with FETES.lock:
            FETES.save()
        fete_fill(key)
    if fresh:
        n = len(st.get("shown") or [])
        for u in list(TOKENS.data):
            with i18n.speaking(lang_of(u)):
                FEED.add(u, tr("{name} : nouvelle playlist commune dans l'appli {msg} ({n} "
                               "morceaux, d'autres arrivent). Elle repart quelques jours après.",
                               name=tr(f['name']), msg=tr(f['msg']), n=n))


def fete_fill(key, songs=None):
    """Remet dans la playlist : morceaux qui vont avec + découvertes arrivées."""
    st = FETES.data.get(key) or {}
    owner, pid = st.get("owner"), st.get("pid")
    if not owner or not pid or owner not in TOKENS.data:
        return 0
    f = holiday_calendar.BY_KEY[key]
    songs = songs if songs is not None else user_library.lib_songs(owner)
    top = []
    if f.get("top"):
        top = [x["id"] for x in sorted(songs, key=lambda x: -int(x.get("playCount") or 0))[:30]]
    ids = holiday_calendar.library_pick(f, songs, top)
    library = matching.Library(songs)
    for a, t in (st.get("final") or {}).values():   # découvertes déjà arrivées
        hit = matching.best_match(a, t, library)
        if hit and hit["id"] not in ids:
            ids.append(hit["id"])
    if ids != st.get("shown"):
        user_library.set_playlist(owner, pid, ids)
        st["shown"] = ids
        with FETES.lock:
            FETES.save()
    return len(ids)


@job
def job_fete_fill(_user, key):
    fete_fill(key)


def fete_tick(today=None):
    """Chaque nuit : crée / met à jour les fêtes en cours, retire les finies."""
    owner = fete_owner()
    if not owner:
        return
    now = time.time()
    live = {f["key"]: tag for f, tag in holiday_calendar.active(today)}
    for key, st in list(FETES.data.items()):
        if key in live or (st.get("until") or 0) > now or not st.get("pid"):
            continue
        holder = st.get("owner") or owner
        try:
            if st["pid"] in user_library.user_playlists(holder):
                user_library.user_call(holder, "deletePlaylist", id=st["pid"])
        except Exception as e:
            print(f"[fêtes] retrait {key} : {e} (je réessaie la nuit prochaine)", flush=True)
            continue
        st["pid"], st["shown"] = None, None
        with FETES.lock:
            FETES.save()
    for key, tag in live.items():
        enqueue_lot(owner, job_fete, key, tag)
    for key, st in list(FETES.data.items()):          # forcées depuis l'Admin
        if key not in live and st.get("pid") and (st.get("until") or 0) > now:
            enqueue(owner, job_fete_fill, key)


def fetes_view():
    owner, now = fete_owner(), time.time()
    out = []
    for x in holiday_calendar.upcoming():
        st = FETES.data.get(x["key"]) or {}
        x["live"] = bool(st.get("pid"))
        x["count"] = len(st.get("shown") or [])
        x["forced"] = (st.get("until") or 0) > now
        out.append(x)
    return {"owner": owner, "items": out, "before": holiday_calendar.DAYS_BEFORE, "after": holiday_calendar.DAYS_AFTER}
