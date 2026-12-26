"""Suivi des ajouts : « en cours de rangement » -> « disponible », puis dans la bonne playlist."""
import time
import traceback

from .. import config, i18n
from ..i18n import tr
from ..music import history, matching, owned
from . import discoveries, playlists_follow, user_library, work
from .store import DISC, FEED, FOLLOW, TOKENS, TRACK, lang_of, this_week

TRACK_EVERY = 90                     # s entre deux vérifications Navidrome
TRACK_DAYS = 7                       # on suit un ajout pendant 7 jours


def track_pass():
    """Un passage : cherche dans Navidrome les ajouts du site pas encore vus,
    les met dans « Mes demandes », prévient d'un seul message par compte."""
    now = time.time()
    newly = {}                                   # compte -> [« artiste — titre »]
    to_pl = {}                                   # compte -> [song ids]
    changed = False
    for e in history.load_added():
        user = e.get("user")
        if not user or e.get("undone"):
            continue
        if now - e.get("ts", now) > TRACK_DAYS * 86400:
            continue
        st = TRACK.data.get(e["id"]) or {}
        if not st.get("sid"):
            try:
                song = owned.already_owned(e.get("artist"), e.get("title"), recent=False)
            except Exception:
                song = None
            if not song or not song.get("id"):
                continue
            # import de playlist : il va dans SA playlist (pas « Mes demandes ») et
            # sans message « disponible » — mais on le marque arrivé (✅ dans Mes ajouts)
            frompl = st.get("playlist")
            st = {"sid": song["id"], "found": now, "pl": bool(frompl), "told": bool(frompl)}
            if frompl:
                st["playlist"] = frompl
            TRACK.data[e["id"]] = st
            changed = True
        if st.get("told") is False:
            newly.setdefault(user, []).append(
                (e["id"], f"{e.get('artist')} — {e.get('title')}"))
        if not st.get("pl") and user in TOKENS.data:
            to_pl.setdefault(user, []).append((e["id"], st["sid"]))
    for user, lst in to_pl.items():
        try:
            pid = user_library.playlist_id(user)
            user_library.user_call(user, "updatePlaylist", playlistId=pid,
                                   songIdToAdd=[sid for _, sid in lst])
            for aid, _ in lst:
                TRACK.data[aid]["pl"] = True
        except Exception as e:
            print(f"[web] playlist de {user} : {e}", flush=True)
    told = {}
    for user, lst in newly.items():
        q = work.busy_info(user)
        if q["running"] or q["waiting"]:         # encore des téléchargements :
            continue                             # on attend la fin pour 1 message
        for aid, _ in lst:
            TRACK.data[aid]["told"] = True
        told[user] = [name for _, name in lst]
        arts = {n.split(" — ", 1)[0] for n in told[user]}
        if len(told[user]) > 1 and len(arts) == 1:      # même artiste : plus court
            told[user] = [n.split(" — ", 1)[1] for n in told[user]] + [f"@{arts.pop()}"]
    if changed or to_pl or told:
        with TRACK.lock:
            TRACK.save()
    for user, names in told.items():
        with i18n.speaking(lang_of(user)):
            pl = (tr(" Ils sont dans ta playlist « {playlist_name} ».", playlist_name=config.PLAYLIST_NAME)
                  if user in TOKENS.data else "")
            by = ""
            if names and names[-1].startswith("@"):
                by = tr(" de {artist}", artist=names.pop()[1:])
            if len(names) == 1:
                FEED.add(user, tr("🎵 Disponible dans l'appli : {names}.{pl}", names=names[0], pl=pl))
            else:
                more = f" (+{len(names) - 5})" if len(names) > 5 else ""
                FEED.add(user, tr("🎵 {n} morceaux{by} sont disponibles dans l'appli : "
                                  "{names}{more}.{pl}",
                                  n=len(names), by=by, names=', '.join(names[:5]), more=more, pl=pl))


def tracker():
    n = 0
    while True:
        time.sleep(TRACK_EVERY)
        n += 1
        try:
            track_pass()
        except Exception:
            traceback.print_exc()
        if n % 10 == 0:                          # ~15 min
            try:
                refresh_playlists()
            except Exception:
                traceback.print_exc()


def refresh_playlists():
    """Toutes les ~15 min : ajoute aux playlists suivies les morceaux arrivés."""
    by_user = {}
    for fid, f in list(FOLLOW.data.items()):
        if f.get("off") or f.get("found", 0) >= f.get("total", 0):
            continue
        if time.time() - max(f.get("created", 0), *(f.get("tried") or {}).values(), 0) > 3 * 86400:
            continue                     # rien de neuf attendu : on attend la nuit
        by_user.setdefault(f["user"], []).append(fid)
    for user, fids in by_user.items():
        if user not in TOKENS.data:
            continue
        i18n.set_lang(lang_of(user))
        try:
            library = matching.Library(user_library.lib_songs(user))
            for fid in fids:
                before = FOLLOW.data[fid].get("found", 0)
                n = playlists_follow.rebuild(fid, library)
                if n and n > before:
                    f = FOLLOW.data[fid]
                    FEED.add(user, tr("📻 {more} titre(s) de plus dans « {name} » "
                                      "({n}/{total}).",
                                      more=n - before, name=f['name'], n=n, total=f.get('total', n)))
        except Exception as e:
            print(f"[playlists] rafraîchissement {user} : {e}", flush=True)
    if by_user:
        with FOLLOW.lock:
            FOLLOW.save()
    for user, d in list(DISC.data.items()):
        if d.get("off") or d.get("week") != this_week() or user not in TOKENS.data:
            continue
        try:
            before = len(d.get("shown") or [])
            n = discoveries.refresh(user)
            if n != before:
                with DISC.lock:
                    DISC.save()
        except Exception as e:
            print(f"[découvertes] rafraîchissement {user} : {e}", flush=True)


def prune():
    """Oublie le suivi des ajouts sortis de l'historique ; une découverte garde le sien."""
    ids = list(TRACK.data)                       # avant l'historique : un ajout y est noté d'abord
    kept = {e["id"] for e in history.load_added()}
    if not kept:                                 # vide ou illisible : dans le doute, rien
        return
    kept |= {it.get("rid") for d in list(DISC.data.values()) for it in d.get("items") or []}
    old = [x for x in ids if x not in kept]
    if old:
        with TRACK.lock:
            for x in old:
                TRACK.data.pop(x, None)
            TRACK.save()


def added_status(e):
    st = TRACK.data.get(e["id"]) or {}
    if st.get("sid"):
        return "ok"
    if time.time() - e.get("ts", 0) > 3 * 3600:
        return "lost"                            # toujours pas vu après 3 h
    return "wait"
