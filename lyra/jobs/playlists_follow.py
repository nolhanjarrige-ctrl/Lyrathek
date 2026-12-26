"""Playlists d'ailleurs copiées dans Navidrome, puis resynchronisées chaque nuit."""
import secrets
import time

from .. import config
from ..i18n import tr
from ..music import history, matching, pace, pipeline, playlist_sources
from ..music.matching import track_key
from . import user_library
from .store import FEED, FOLLOW, TOKENS, TRACK
from .work import job


def _norm_tracks(items):
    """[(artiste, titre[, url])] -> ([(artiste, titre)] sans doublon, {clé: url})."""
    tracks, urls = [], {}
    for it in items:
        a, t = (it[0] or "").strip(), (it[1] or "").strip()
        if not t:
            continue
        if (a, t) not in tracks:
            tracks.append((a, t))
        if len(it) > 2 and it[2]:
            urls.setdefault(track_key(a, t), it[2])
    return tracks, urls


def rebuild(fid, library=None):
    """Recompose la playlist suivie : les morceaux présents (`library` : matching.Library),
    dans l'ordre de la source. Renvoie le nombre de morceaux trouvés (None si la playlist a été
    supprimée dans l'appli : on arrête alors le suivi)."""
    f = FOLLOW.data.get(fid)
    if not f or f.get("off"):
        return 0
    user = f["user"]
    if f["pid"] not in user_library.user_playlists(user):
        f["off"] = "supprimée dans l'appli"
        FEED.add(user, tr("📻 Tu as supprimé la playlist « {name} » : je ne la suis plus.",
                          name=f['name']))
        return None
    library = library or matching.Library(user_library.lib_songs(user))
    ids, seen = [], set()
    for a, t in f["tracks"]:
        k = track_key(a, t)
        sid = f["ids"].get(k)
        if sid not in library.by_id:
            want = f["final"].get(k) or [a, t]
            hit = matching.best_match(want[0], want[1], library)
            if not hit and want != [a, t]:
                hit = matching.best_match(a, t, library)
            sid = hit["id"] if hit else None
            if sid:
                f["ids"][k] = sid
        if sid and sid not in seen:
            seen.add(sid)
            ids.append(sid)
    user_library.set_playlist(user, f["pid"], ids)
    f["found"], f["total"] = len(ids), len(f["tracks"])
    return len(ids)


def download_missing(user, tracks, f, budget, label):
    """Télécharge les titres absents (dans la file du site, au nom du compte)."""
    ok = quarantined = 0
    fails = []
    if not config.DOWNLOADS:
        return ok, quarantined, fails
    for i, (a, t) in enumerate(tracks[:budget], 1):
        pace.between()
        t0 = time.time()
        f.setdefault("tried", {})[track_key(a, t)] = int(t0)
        try:
            url = (f.get("urls") or {}).get(track_key(a, t))
            # vidéo de la playlist (YouTube / SoundCloud) : on télécharge CELLE-LÀ,
            # avec l'artiste/titre de la playlist (sauf si la recherche trouve mieux)
            st = pipeline.process_track(user, a, t,
                                        download_specs=[url] if url else None, announce=False,
                                        trusted={"artist": a, "title": t, "direct": True}
                                        if url and a else None)
            # Pas toujours celui-ci : une demande courte du même compte a pu passer pendant une attente
            e = history.last_added(user, t0) if st == "ok" else None
            if e:
                f["final"][track_key(a, t)] = [e.get("artist"), e.get("title")]
                with TRACK.lock:
                    TRACK.data[e["id"]] = {"playlist": f.get("pid") or True}
                    TRACK.save()
            if st == "ok":
                ok += 1
            elif st == "quarantine":
                quarantined += 1
        except pace.Refused:
            f["tried"].pop(track_key(a, t), None)
            raise
        except Exception as ex:
            fails.append(f"{a} – {t}" if a else t)
            print(f"[playlists] échec « {a} - {t} » : {ex}", flush=True)
        if i % 10 == 0 and i < min(len(tracks), budget):
            FEED.add(user, tr("… {label} : {i}/{n} téléchargés",
                              label=label, i=i, n=min(len(tracks), budget)))
    return ok, quarantined, fails


@job
def job_playlist_import(user, info):
    src = playlist_sources.SOURCES.get(info["source"], info["source"])
    if user not in TOKENS.data:
        FEED.add(user, tr("⚠️ Pour créer la playlist dans l'appli, reconnecte-toi une fois "
                          "(bouton « Se déconnecter » puis connexion)."))
        return
    for fid, f in list(FOLLOW.data.items()):
        if f["user"] == user and f["source"] == info["source"] and f["sid"] == info["id"] \
                and not f.get("off"):
            FEED.add(user, tr("📻 Je suis déjà cette playlist (« {name} ») : je la "
                              "resynchronise.",
                              name=f['name']))
            return job_playlist_sync(user, fid, manual=True)
    FEED.add(user, tr("📻 Lecture de la playlist {src}…", src=src))
    try:
        name, items = playlist_sources.fetch(info)
    except Exception as e:
        FEED.add(user, tr("❌ Playlist {src} illisible : {why}", src=src, why=str(e)[:200]))
        return
    tracks, urls = _norm_tracks(items)
    if not tracks:
        FEED.add(user, tr("❌ La playlist {src} est vide ou privée.", src=src))
        return
    pid, final = user_library.make_playlist(
        user, name, tr("Copie de « {name} » ({src}), resynchronisée chaque nuit par Lyrathek.",
                       name=name, src=src))
    fid = secrets.token_hex(5)
    f = {"user": user, "source": info["source"], "sid": info["id"], "url": info["url"],
         "name": final, "pid": pid, "tracks": tracks, "ids": {}, "final": {}, "urls": urls,
         "created": time.time(), "synced": time.time(), "found": 0, "total": len(tracks)}
    with FOLLOW.lock:
        FOLLOW.data[fid] = f
        FOLLOW.save()
    have = rebuild(fid)
    missing = [(a, t) for a, t in tracks if track_key(a, t) not in f["ids"]]
    msg = tr("📻 Playlist « {final} » créée dans l'appli : {n} titres, {have} déjà dans Lyrathek.",
             final=final, n=len(tracks), have=have)
    if len(missing) > config.PLAYLIST_MAX:
        rest = len(missing) - config.PLAYLIST_MAX
        msg += (tr(" Je télécharge les {pl_max} premiers manquants (plafond). Les {rest} "
                   "autres suivront, {pl_sync_max} par nuit.",
                   pl_max=config.PLAYLIST_MAX, rest=rest, pl_sync_max=config.PLAYLIST_SYNC_MAX))
    elif missing:
        msg += (tr(" Je télécharge les {n} manquants. Ils s'ajouteront à la playlist au fur "
                   "et à mesure.",
                   n=len(missing)))
    FEED.add(user, msg)
    with FOLLOW.lock:
        FOLLOW.save()
    if missing:
        ok, q, fails = download_missing(user, missing, f, config.PLAYLIST_MAX, f"« {final} »")
        msg = (tr("✅ « {final} » : {ok} téléchargé(s)", final=final, ok=ok)
               + (tr(", {q} à choisir (plus haut)", q=q) if q else "")
               + (tr(", {n} introuvable(s)", n=len(fails)) if fails else "")
               + tr(". Ils apparaissent dans la playlist dès leur rangement (quelques "
                    "minutes)."))
        if fails:
            msg += "\n❌ " + " · ".join(fails[:8]) + (f" (+{len(fails) - 8})" if len(fails) > 8 else "")
        FEED.add(user, msg)
        with FOLLOW.lock:
            FOLLOW.save()


@job
def job_playlist_sync(user, fid, manual=False):
    """Relit la source : nouveaux titres téléchargés, retirés -> sortent de la playlist."""
    f = FOLLOW.data.get(fid)
    if not f or f.get("off") or f["user"] != user:
        return
    info = {"source": f["source"], "id": f["sid"], "url": f["url"]}
    try:
        _name, items = playlist_sources.fetch(info)
    except Exception as e:
        print(f"[playlists] resynchro « {f['name']} » : {e}", flush=True)
        if manual:
            FEED.add(user, tr("❌ « {name} » : source illisible ({why}).",
                              name=f['name'], why=str(e)[:150]))
        return
    tracks, urls = _norm_tracks(items)
    if not tracks:
        return
    f.setdefault("urls", {}).update(urls)
    old = {track_key(a, t) for a, t in f["tracks"]}
    added = [(a, t) for a, t in tracks if track_key(a, t) not in old]
    removed = len(old - {track_key(a, t) for a, t in tracks})
    f["tracks"], f["synced"] = tracks, time.time()
    if rebuild(fid) is None:
        with FOLLOW.lock:
            FOLLOW.save()
        return
    tried = f.get("tried") or {}
    # à télécharger : les nouveaux, puis le reste jamais tenté (au-delà du plafond
    # de l'import) — par lots de LYRA_PLAYLIST_SYNC_MAX par nuit ; un échec n'est pas retenté
    missing = [(a, t) for a, t in added if track_key(a, t) not in f["ids"]]
    missing += [(a, t) for a, t in tracks if track_key(a, t) not in f["ids"]
                and track_key(a, t) not in tried and (a, t) not in missing]
    if not config.DOWNLOADS:
        missing = []
    left = max(0, len(missing) - config.PLAYLIST_SYNC_MAX)
    with FOLLOW.lock:
        FOLLOW.save()
    if added or removed or manual or missing:
        FEED.add(user, tr("📻 « {name} » resynchronisée : {n} nouveau(x), {removed} "
                          "retiré(s) à la source",
                          name=f['name'], n=len(added), removed=removed)
                       + (tr(", {n} à télécharger", n=min(len(missing), config.PLAYLIST_SYNC_MAX))
                          + (tr(" (encore {left} les nuits suivantes)", left=left) if left else "") + "…"
                          if missing else "."))
    if missing:
        download_missing(user, missing, f, config.PLAYLIST_SYNC_MAX, f"« {f['name']} »")
        with FOLLOW.lock:
            FOLLOW.save()
