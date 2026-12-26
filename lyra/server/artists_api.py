"""La carte d'un artiste (ses titres, ses albums) et les artistes suivis."""
import time

from ..i18n import tr
from ..jobs import artist_follow, artists, requests
from ..jobs.store import ARTFOL, FEED
from ..jobs.work import enqueue, enqueue_lot
from .handler import text


def _number(b, key):
    """Un rang dans une liste ; -1 s'il n'en est pas un."""
    value = str(b.get(key))
    return int(value) if value.isdecimal() else -1


def card(site, user):
    b = site.json_body()
    it = FEED.get(user, b.get("id") or "")
    if not it or it.get("kind") != "artist" or it.get("used"):
        return site.send(409, {"error": tr("Déjà traité ou expiré.")})
    ex = it.get("extra") or {}
    tracks = ex.get("tracks") or []
    mode = b.get("mode")
    if mode == "album":
        k = _number(b, "k")
        if not 0 <= k < len(ex.get("albums") or []):
            raise ValueError(tr("album inconnu"))
        FEED.add(user, f"📀 J'ouvre « {ex['albums'][k]['title']} »…")
        enqueue(user, artists.job_album, it["id"], k, ex["albums"][k], ex.get("name"))
        return site.send(200, {"ok": True})
    if mode == "alt":                         # « Pas lui ? » -> autre artiste
        alts = ex.get("alts") or []
        k = _number(b, "k")
        if not 0 <= k < len(alts):
            raise ValueError(tr("artiste inconnu"))
        FEED.mark_used(user, it["id"], f"→ {alts[k]['name']}")
        others = [a for a in [{"name": ex.get("name"), "browseId": ex.get("browseId"),
                               "cover": ex.get("cover")}] + alts if a is not alts[k]]
        enqueue(user, artists.show_artist, {**alts[k], "typo": False, "alts": others[:3]},
                ex.get("query") or alts[k]["name"])
        return site.send(200, {"ok": True})
    if mode == "close":
        FEED.mark_used(user, it["id"], tr("Fermé"))
        return site.send(200, {"ok": True})
    if mode == "title":                       # faux positif : c'était un titre
        FEED.mark_used(user, it["id"], tr("Recherche par titre"))
        enqueue(user, requests.job_text, ex.get("query") or "", True)
        return site.send(200, {"ok": True})
    if mode == "all":
        picks = list(range(len(tracks)))
    else:
        given = b.get("picks")
        picks = sorted({int(k) for k in (given if isinstance(given, list) else []) if str(k).isdecimal()})
    picks = [k for k in picks if k < len(tracks) and not tracks[k].get("owned")
             and not tracks[k].get("asked")]
    if not picks:
        raise ValueError(tr("Ces morceaux sont déjà là ou déjà demandés."))
    def _mark(ex):
        for k in picks:
            ex["tracks"][k]["asked"] = True
    FEED.update_extra(user, it["id"], _mark)
    # Les morceaux partent avec la demande : la carte peut quitter le fil avant son tour
    chosen = {"name": ex.get("name"), "tracks": [tracks[k] for k in picks]}
    (enqueue_lot if len(picks) > 1 else enqueue)(user, artists.job_artist, it["id"], picks, chosen)
    return site.send(200, {"ok": True})


def _cap(b):
    """Le plafond demandé, en titres par semaine."""
    try:
        cap = int(b.get("cap", 25))
    except (TypeError, ValueError):
        cap = 25
    return cap if cap in artist_follow.ART_CAPS else 25


def follow(site, user):
    b = site.json_body()
    cap = _cap(b)
    if b.get("browseId"):                         # depuis les propositions
        ex = {"name": str(b.get("name") or "")[:100],
              "browseId": str(b["browseId"])[:80], "cover": b.get("cover")}
    else:
        it = FEED.get(user, b.get("id") or "")
        ex = (it or {}).get("extra") or {}
    if not artist_follow.follow_key(ex) or ex.get("album") or not ex.get("name"):
        return site.send(404, {"error": tr("artiste introuvable")})
    try:
        fid, fresh = artist_follow.artist_follow(user, ex["name"], ex.get("browseId"),
                                                 ex.get("cover"), cap, ex.get("channel"))
    except Exception as e:
        return site.send(502, {"error": f"YouTube : {str(e)[:150]}"})
    if fresh:
        limit = tr("{cap} titres max par semaine", cap=cap) if cap else tr("sans limite")
        FEED.add(user, (
            tr("🔔 Tu suis {name} : ses prochaines vidéos arriveront toutes "
               "seules dans Lyrathek ({limit}). Pour son catalogue actuel : « "
               "Tout prendre ».",
               name=ex['name'], limit=limit)
            if ex.get("channel") else
            tr("🔔 Tu suis {name} : ses prochains albums et singles "
               "arriveront tout seuls dans Lyrathek ({limit}). Pour son "
               "catalogue actuel : « Tout prendre ».",
               name=ex['name'], limit=limit)))
    return site.send(200, {"ok": True, "id": fid})


def _change(site, user, b, **values):
    """Modifie un artiste suivi par ce compte. False : ce n'en est pas un, et la réponse est partie."""
    f = ARTFOL.data.get(text(b, "fid"))
    if not f or f["user"] != user:
        site.send(404, {"error": tr("artiste introuvable")})
        return False
    with ARTFOL.lock:
        f.update(values)
        ARTFOL.save()
    return True


def unfollow(site, user):
    if _change(site, user, site.json_body(), off=time.time()):
        site.send(200, {"ok": True})


def set_cap(site, user):
    b = site.json_body()
    if _change(site, user, b, cap=_cap(b)):
        site.send(200, {"ok": True})


def check(site, user):
    b = site.json_body()
    if _change(site, user, b):
        enqueue_lot(user, artist_follow.job_artist_check, b["fid"], True)
        site.send(200, {"ok": True})
