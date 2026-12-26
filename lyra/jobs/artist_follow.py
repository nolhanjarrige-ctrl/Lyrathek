"""Artistes suivis : leurs nouveaux albums et singles arrivent tout seuls."""
import secrets
import time

from ..i18n import tr
from ..music import filing, history, owned, pace
from ..music.smart_search import norm
from ..music.ytmusic import ytm
from . import artists, channels
from .store import ARTFOL, FEED, TRACK, this_week
from .work import job

ART_CAPS = (10, 25, 50, 0)          # titres par semaine (0 = sans limite)
TRIES = 7                           # nuits d'essais avant de renoncer à un titre


def follow_key(x):
    """Ce qu'on suit : la page artiste YouTube Music, ou la chaîne YouTube."""
    return x.get("channel") or x.get("browseId")


def artist_followed(user, key):
    for fid, f in list(ARTFOL.data.items()):
        if f["user"] == user and follow_key(f) == key and not f.get("off"):
            return fid
    return None


def artist_releases(browse_id, complete=False):
    """Albums, EP et singles de l'artiste : [{id, title, type, year}]. `complete` : lève une
    erreur plutôt que de rendre les seuls albums visibles sur sa page."""
    yt = ytm()
    a = yt.get_artist(browse_id)
    out, seen = [], set()
    for key, kind in (("albums", tr("Album")), ("singles", "Single")):
        sec = a.get(key) or {}
        raw = sec.get("results") or []
        if sec.get("browseId") and sec.get("params"):
            try:
                full = yt.get_artist_albums(sec["browseId"], sec["params"])
                if complete and raw and not full:
                    raise RuntimeError(tr("aucune réponse"))
                raw = full or raw
            except Exception as e:
                if complete:
                    raise
                print(f"[artistes] liste {key} complète impossible ({e})", flush=True)
        for r in raw:
            bid = r.get("browseId")
            if bid and r.get("title") and bid not in seen:
                seen.add(bid)
                out.append({"id": bid, "title": r["title"], "year": str(r.get("year") or ""),
                            "type": r.get("type") or kind})
    return out


def _week_n(f):
    """Titres déjà téléchargés cette semaine (remis à 0 chaque lundi)."""
    if f.get("week") != this_week():
        f["week"], f["week_n"] = this_week(), 0
    return f.get("week_n", 0)


def artist_follow(user, name, browse_id, cover, cap, channel=None):
    fid = artist_followed(user, channel or browse_id)
    if fid:
        ARTFOL.data[fid]["cap"] = cap
        with ARTFOL.lock:
            ARTFOL.save()
        return fid, False
    if channel:                                   # les vidéos actuelles = déjà vues
        known = [v["videoId"] for v in channels.channel_videos(channel)[2]]
    else:                                         # le catalogue actuel = déjà vu
        # Une sortie oubliée ici passerait pour nouvelle demain, et serait téléchargée
        known = [r["id"] for r in artist_releases(browse_id, complete=True)]
    fid = secrets.token_hex(5)
    with ARTFOL.lock:
        ARTFOL.data[fid] = {"user": user, "name": name, "browseId": browse_id,
                            "channel": channel,
                            "cover": cover, "cap": cap, "known": known,
                            "queue": [], "created": time.time(), "checked": time.time(),
                            "got": 0, "last": None}
        ARTFOL.save()
    return fid, True


def _new_videos(vids, known):
    """Les vidéos inconnues de la liste, sauf celles d'après la dernière connue : la liste est
    coupée, et une vieille vidéo y revient dès qu'une autre est supprimée."""
    last = max((i for i, v in enumerate(vids) if v["videoId"] in known), default=len(vids))
    return [v for v in vids[:last] if v["videoId"] not in known]


@job
def job_artist_check(user, fid, manual=False):
    """Nouvelles sorties depuis la dernière fois -> file de l'artiste ->
    téléchargées dans la limite du plafond de la semaine."""
    f = ARTFOL.data.get(fid)
    if not f or f.get("off") or f["user"] != user:
        return
    try:
        if f.get("channel"):
            _n, _c, vids = channels.channel_videos(f["channel"])
            rel = []
        else:
            vids, rel = [], artist_releases(f["browseId"])
    except Exception as e:
        print(f"[artistes] {f['name']} : {e}", flush=True)
        if manual:
            FEED.add(user, tr("❌ {name} : YouTube ne répond pas, je réessaie cette nuit.",
                              name=f['name']))
        return
    known = set(f["known"])
    new = [r for r in rel if r["id"] not in known]
    fresh = _new_videos(vids, known)
    have = artists.owned_titles(f["name"]) if (new or fresh) else set()
    queued = {norm(t["title"]) for t in f["queue"]}
    news = []
    vnew = []
    for v in reversed(fresh):                     # chaîne : les plus anciennes d'abord
        f["known"].append(v["videoId"])
        k = norm(v["title"])
        if k in have or k in queued or norm(f"{v['artist']} {v['title']}") in have:
            continue
        queued.add(k)
        f["queue"].append(v)
        vnew.append(v["title"])
    if vnew:
        news.append(tr("{n} nouvelle(s) vidéo(s) : ", n=len(vnew)) + ", ".join(f"« {t} »" for t in vnew[:4])
                    + (f" (+{len(vnew) - 4})" if len(vnew) > 4 else ""))
    for r in new:
        try:
            alb = ytm().get_album(r["id"])
        except Exception as e:
            print(f"[artistes] {r['title']} illisible : {e}", flush=True)
            continue                              # retentée la nuit prochaine
        f["known"].append(r["id"])
        cover = artists.thumb(alb.get("thumbnails"))
        artist = ", ".join(x["name"] for x in (alb.get("artists") or [])
                           if x.get("name")) or f["name"]
        n = 0
        for t in alb.get("tracks") or []:
            k = norm(t.get("title"))
            if not t.get("videoId") or not k or k in have or k in queued:
                continue                          # déjà là (ex. single puis album)
            queued.add(k)
            f["queue"].append({"videoId": t["videoId"], "title": t["title"],
                               "artist": ", ".join(x["name"] for x in (t.get("artists") or [])
                                                   if x.get("name")) or artist,
                               "album": alb.get("title") or r["title"], "cover": cover})
            n += 1
        year = f", {r['year']}" if r.get("year") else ""
        what = tr(", {n} titre(s)", n=n) if n else ", rien de nouveau"
        news.append(f"« {r['title']} » ({r['type'].lower()}{year}{what})")
    f["checked"] = time.time()
    left = (f["cap"] - _week_n(f)) if f["cap"] else len(f["queue"])
    batch = f["queue"][:max(0, left)]
    with ARTFOL.lock:
        ARTFOL.save()
    if news:
        FEED.add(user, f"🆕 {f['name']} : " + " · ".join(news[:5])
                       + (f" (+{len(news) - 5})" if len(news) > 5 else "") + ".")
    elif manual:
        FEED.add(user, tr("🔔 {name} : rien de neuf pour l'instant", name=f['name'])
                       + (tr(" ({more} titre(s) en attente du plafond).",
                             more=len(f['queue']))
                          if f["queue"] else "."))
    if not batch:
        if f["queue"] and news:
            FEED.add(user, tr("⏳ {name} : plafond de la semaine atteint, {n} titre(s) "
                              "arriveront lundi.",
                              name=f['name'], n=len(f['queue'])))
        return
    ok, fails, later = 0, [], 0

    def treated(new):                             # au fur et à mesure : un lot dure
        with ARTFOL.lock:
            if c not in f["queue"]:
                return
            f["queue"].remove(c)
            f["week_n"] = _week_n(f) + new
            f["got"] = f.get("got", 0) + new
            if new:
                f["last"] = time.time()
            ARTFOL.save()

    for c in batch:
        pace.between()
        t0 = time.time()
        try:
            new = (not owned.already_owned(c.get("artist"), c.get("title"))
                   and filing.fetch_candidate(user, c))
            treated(1 if new else 0)
            if not new:
                continue
            ok += 1
            e = history.last_added(user, t0)
            if e:                                 # hors « Mes demandes »
                with TRACK.lock:
                    TRACK.data[e["id"]] = {"playlist": True}
                    TRACK.save()
        except pace.Refused:
            raise
        except Exception as ex:
            # Une panne d'un soir (YouTube, réseau, disque) ne doit pas faire perdre une sortie
            c["tries"] = c.get("tries", 0) + (not manual)
            if c["tries"] >= TRIES:
                treated(0)
                fails.append(c["title"])
            else:
                later += 1
                with ARTFOL.lock:
                    ARTFOL.save()
            print(f"[artistes] échec « {c['artist']} - {c['title']} » : {ex}", flush=True)
    if not (ok or fails or manual or news):
        return                                    # toujours en panne : c'est déjà dit
    rest = len(f["queue"]) - later
    FEED.add(user, tr("✅ {name} : {ok} nouveau(x) titre(s) ajouté(s)", name=f['name'], ok=ok)
                   + (tr(", {n} introuvable(s)", n=len(fails)) if fails else "")
                   + (tr(", {n} à réessayer la nuit prochaine", n=later) if later else "")
                   + (tr(" ; {n} autre(s) lundi (plafond {cap}/semaine)",
                         n=rest, cap=f['cap'])
                      if rest > 0 else "")
                   + tr(". Ils arrivent dans l'appli d'ici quelques minutes."))


def artists_view(user):
    out = []
    for fid, f in list(ARTFOL.data.items()):
        if f["user"] != user or f.get("off"):
            continue
        out.append({"id": fid, "name": f["name"], "cover": f.get("cover"), "cap": f["cap"],
                    "got": f.get("got", 0), "waiting": len(f.get("queue") or []),
                    "checked": history.ago(f.get("checked")),
                    "last": history.ago(f["last"]) if f.get("last") else None})
    out.sort(key=lambda x: x["name"].lower())
    return out
