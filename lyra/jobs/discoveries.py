"""Découvertes de la semaine : téléchargées le lundi, retirées si personne ne les écoute."""
import time

from .. import config
from ..i18n import tr
from ..music import discover, history, pace, pipeline
from . import user_library
from .store import DISC, FEED, FOLLOW, TOKENS, TRACK, this_week
from .work import job


def _disc(user):
    return DISC.data.setdefault(user, {"pid": None, "week": None, "items": [], "seen": []})


def disc_playlist(user, d):
    """Id de la playlist « Découvertes » (créée au besoin). None si la personne
    l'a supprimée dans l'appli : on respecte, plus de découvertes."""
    if d.get("off"):
        return None
    if d.get("pid"):
        if d["pid"] in user_library.user_playlists(user):
            return d["pid"]
        d["off"] = "supprimée dans l'appli"
        FEED.add(user, tr("🌍 Tu as supprimé « {discover_name} » : je n'en propose plus. "
                          "(Bouton « Réactiver » dans Mes ajouts → Mes playlists.)",
                          discover_name=tr(discover.DISCOVER_NAME)))
        return None
    d["pid"], _ = user_library.make_playlist(
        user, tr(discover.DISCOVER_NAME),
        tr("{disc_n} morceaux hors de Lyrathek, choisis d'après tes écoutes. "
           "Renouvelée chaque lundi. Pas écoutés ni ❤️ en {more} semaines "
           ": retirés de Lyrathek.",
           disc_n=config.DISCOVER_WEEKLY, more=config.DISCOVER_KEEP_DAYS // 7))
    return d["pid"]


def refresh(user):
    """Remet dans la playlist les découvertes de la semaine déjà arrivées."""
    d = DISC.data.get(user)
    if not d or d.get("off") or not d.get("pid"):
        return 0
    ids = []
    for it in d["items"]:
        if it.get("week") != d.get("week") or it.get("gone"):
            continue
        sid = it.get("sid") or (TRACK.data.get(it.get("rid") or "") or {}).get("sid")
        if sid:
            it["sid"] = sid
            ids.append(sid)
    if ids != d.get("shown"):
        user_library.set_playlist(user, d["pid"], ids)
        d["shown"] = ids
    return len(ids)


def _disc_in_use(sid, owner):
    """Quelqu'un l'a écoutée, aimée, ou l'a dans une playlist suivie ?"""
    for fol in FOLLOW.data.values():
        if not fol.get("off") and sid in (fol.get("ids") or {}).values():
            return True
    for u in list(TOKENS.data):
        try:
            s = user_library.user_call(u, "getSong", id=sid).get("song") or {}
        except Exception:
            if u == owner:
                return True              # doute sur le compte concerné : on garde
            continue
        if int(s.get("playCount") or 0) > 0 or s.get("starred"):
            return True
    return False


@job
def disc_cleanup(user):
    """Découvertes de plus de LYRA_DISCOVER_KEEP_DAYS jours, jamais écoutées ni ❤️ (par
    personne) -> corbeille (_corbeille_music, récupérables)."""
    d = DISC.data.get(user)
    if not d:
        return
    now, gone = time.time(), []
    for it in d["items"]:
        if it.get("gone") or it.get("kept") or now - it.get("ts", now) < config.DISCOVER_KEEP_DAYS * 86400:
            continue
        sid = it.get("sid") or (TRACK.data.get(it.get("rid") or "") or {}).get("sid")
        if not sid:
            it["gone"] = "jamais arrivée"
            continue
        if _disc_in_use(sid, user):
            it["kept"] = True            # écoutée : elle reste, pour de bon
            continue
        msg = history.do_undo(it["rid"])
        it["gone"] = "corbeille" if msg.startswith("🗑") else (msg[:80] or "déjà retirée")
        if msg.startswith("🗑"):
            gone.append(f"{it['artist']} — {it['title']}")
    # on oublie les vieilles fiches (les clés restent dans « seen » : jamais reproposées)
    d["items"] = [it for it in d["items"] if now - it.get("ts", now) < (config.DISCOVER_KEEP_DAYS + 60) * 86400]
    with DISC.lock:
        DISC.save()
    if gone:
        FEED.add(user, tr("🧹 {n} découverte(s) jamais écoutée(s) retirée(s) de Lyrathek (dans "
                          "la corbeille, récupérables) : ",
                          n=len(gone)) + ", ".join(gone[:5])
                       + (f" (+{len(gone) - 5})" if len(gone) > 5 else "") + ".")


@job
def job_discover(user, manual=False):
    if user not in TOKENS.data:
        if manual:
            FEED.add(user, tr("⚠️ Reconnecte-toi une fois (« Se déconnecter » puis "
                              "connexion) pour recevoir des découvertes."))
        return
    d = _disc(user)
    if manual and d.get("off"):
        d.pop("off", None)
        d["pid"] = None
    week = this_week()
    if d.get("week") == week and not manual:
        return
    try:
        disc_cleanup(user)
    except Exception as e:
        print(f"[découvertes] ménage {user} : {e}", flush=True)
    songs = user_library.lib_songs(user)
    done = {it["key"] for it in d["items"] if it.get("week") == week}
    if manual and len(done) >= config.DISCOVER_WEEKLY:
        FEED.add(user, tr("🌍 Tes découvertes de cette semaine sont déjà là. Les suivantes : "
                          "lundi."))
        return
    cands = discover.discover_candidates(songs, f"{user}|{week}",
                                         exclude=set(d["seen"]) | done)
    if not cands:
        if manual:
            FEED.add(user, tr("🌍 Pas encore assez d'écoutes pour te proposer des "
                              "découvertes : écoute quelques morceaux dans l'appli et "
                              "réessaie."))
        return
    pid = disc_playlist(user, d)
    if not pid:
        with DISC.lock:
            DISC.save()
        return
    if d.get("week") != week:                    # nouvelle semaine : on repart de zéro
        d["week"], d["shown"] = week, None
        user_library.set_playlist(user, pid, [])
    with DISC.lock:
        DISC.save()
    want, ok, tries, because = config.DISCOVER_WEEKLY - len(done), 0, 0, []
    FEED.add(user, tr("🌍 Je cherche tes {want} découvertes de la semaine…", want=want))
    for c in cands:
        if ok >= want or tries >= want * 2:
            break
        tries += 1
        pace.between()
        t0 = time.time()
        d["seen"].append(c["key"])
        try:
            st = pipeline.process_track(user, c["artist"], c["title"], announce=False,
                                        trusted={"artist": c["artist"], "title": c["title"],
                                                 "album": c.get("album"), "cover": c.get("cover")})
        except pace.Refused:
            raise
        except Exception as ex:
            print(f"[découvertes] échec « {c['artist']} - {c['title']} » : {ex}", flush=True)
            continue
        e = history.last_added(user, t0)
        if st == "ok" and e:
            with TRACK.lock:
                TRACK.data[e["id"]] = {"playlist": pid}
                TRACK.save()
            d["items"].append({"key": c["key"], "artist": e.get("artist") or c["artist"],
                               "title": e.get("title") or c["title"], "rid": e["id"],
                               "ts": time.time(), "week": week, "because": c["because"]})
            ok += 1
            if c["because"] not in because:
                because.append(c["because"])
    d["seen"] = d["seen"][-1500:]
    with DISC.lock:
        DISC.save()
    if ok:
        FEED.add(user, tr("🌍 {ok} découverte(s) cette semaine, d'artistes proches de "
                          "{names} : playlist « {discover_name} » (elles arrivent au fur et "
                          "à mesure). Écoute ou ❤️ celles que tu veux garder : les autres "
                          "partiront dans {more} semaines.",
                          ok=ok, names=', '.join(because[:4]), discover_name=tr(discover.DISCOVER_NAME),
                          more=config.DISCOVER_KEEP_DAYS // 7))
    elif manual:
        FEED.add(user, tr("🌍 Rien trouvé de neuf cette fois, je réessaie lundi."))


def disc_view(user):
    d = DISC.data.get(user) or {}
    week = this_week()
    cur = [it for it in d.get("items") or [] if it.get("week") == week and not it.get("gone")]
    return {"off": bool(d.get("off")), "done": d.get("week") == week and bool(cur),
            "count": len(cur), "arrived": sum(1 for it in cur if it.get("sid")),
            "n": config.DISCOVER_WEEKLY, "keep_weeks": config.DISCOVER_KEEP_DAYS // 7}
