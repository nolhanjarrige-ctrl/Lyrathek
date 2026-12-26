"""Les playlists du compte : liste, partage, suivi, découvertes."""
import time
import urllib.parse

from .. import config
from ..i18n import tr
from ..jobs import artist_follow, discoveries, playlists_follow, user_library
from ..jobs.store import AUTOPL, DISC, FOLLOW, TOKENS
from ..jobs.work import enqueue_lot
from ..music import history, playlist_auto, playlist_sources
from .handler import text

_SHARING = {"ok": None, "ts": 0}


def sharing_on(user):
    """Le partage par lien est-il activé dans Navidrome (ND_ENABLESHARING) ?"""
    if time.time() - _SHARING["ts"] > 600:
        try:
            user_library.user_call(user, "getShares")
            _SHARING["ok"] = True
        except Exception:
            _SHARING["ok"] = False
        _SHARING["ts"] = time.time()
    return bool(_SHARING["ok"])


def public_url(url):
    """Le lien rendu par Navidrome pointe sur son adresse locale : on le
    remet sur l'adresse publique (LYRA_LISTEN_URL)."""
    if not config.LISTEN_URL:
        return url
    p = urllib.parse.urlparse(url or "")
    base = urllib.parse.urlparse(config.LISTEN_URL)
    return urllib.parse.urlunparse((base.scheme, base.netloc, p.path, "", p.query, ""))


def pl_owned(user, pid):
    p = user_library.user_playlists(user).get(pid)
    if not p:
        raise PermissionError(tr("playlist introuvable"))
    return p


def playlists_view(user):
    out = []
    for fid, f in list(FOLLOW.data.items()):
        if f["user"] != user or f.get("off"):
            continue
        out.append({"id": fid, "name": f["name"], "source": playlist_sources.SOURCES.get(f["source"], f["source"]),
                    "url": f["url"], "found": f.get("found", 0), "total": f.get("total", 0),
                    "synced": history.ago(f.get("synced") or f.get("created"))})
    out.sort(key=lambda x: x["name"].lower())
    auto = [tr(n) for k, n, _ in playlist_auto.AUTO if (AUTOPL.data.get(user) or {}).get(k) not in (None, "off")]
    mine, others, sharing = [], [], False
    if user in TOKENS.data:
        try:
            res = user_library.user_call(user, "getPlaylists")
            follow_by_pid = {f["pid"]: fid for fid, f in list(FOLLOW.data.items())
                             if f["user"] == user and not f.get("off")}
            auto_pids = set((AUTOPL.data.get(user) or {}).values())
            auto_pids.add((DISC.data.get(user) or {}).get("pid"))
            for p in (res.get("playlists") or {}).get("playlist") or []:
                item = {"pid": p["id"], "name": p.get("name"), "count": p.get("songCount", 0),
                        "public": bool(p.get("public"))}
                if user_library.owns(user, p):
                    item["follow"] = follow_by_pid.get(p["id"])
                    item["auto"] = p["id"] in auto_pids
                    mine.append(item)
                elif p.get("public"):
                    item["owner"] = p.get("owner")
                    others.append(item)
            sharing = sharing_on(user)
        except Exception as e:
            print(f"[playlists] liste {user} : {e}", flush=True)
    mine.sort(key=lambda x: (x["name"] or "").lower())
    others.sort(key=lambda x: (x["owner"] or "", (x["name"] or "").lower()))
    return {"followed": out, "auto": auto, "relogin": user not in TOKENS.data,
            "mine": mine, "others": others, "sharing": sharing, "discover": discoveries.disc_view(user),
            "artists": artist_follow.artists_view(user)}


def playlists(site, user):
    return site.send(200, playlists_view(user))


def set_public(site, user):
    b = site.json_body()
    pid, on = str(b.get("pid") or ""), bool(b.get("on"))
    try:
        pl_owned(user, pid)
        user_library.user_call(user, "updatePlaylist", playlistId=pid, public="true" if on else "false")
    except PermissionError as e:
        return site.send(404, {"error": str(e)})
    except Exception as e:
        return site.send(502, {"error": str(e)[:200]})
    return site.send(200, {"ok": True, "public": on})


def share(site, user):
    """Lien d'écoute sans compte, valable `days` jours."""
    b = site.json_body()
    pid = str(b.get("pid") or "")
    try:
        p = pl_owned(user, pid)
        days = int(b.get("days") or 30)
        exp = int((time.time() + min(max(days, 1), 365) * 86400) * 1000)
        res = user_library.user_call(user, "createShare", id=pid, expires=exp,
                                     description=f"Playlist « {p['name']} » — Lyrathek")
        sh = ((res.get("shares") or {}).get("share") or [{}])[0]
        if not sh.get("url"):
            raise RuntimeError(tr("Navidrome n'a pas rendu de lien"))
        return site.send(200, {"url": public_url(sh["url"]), "days": days})
    except PermissionError as e:
        return site.send(404, {"error": str(e)})
    except Exception as e:
        msg = str(e)
        if "shar" in msg.lower() or "70" in msg:
            msg = (tr("Le partage par lien n'est pas activé dans Navidrome "
                      "(ND_ENABLESHARING=true)."))
        return site.send(502, {"error": msg[:200]})


def discover(site, user):
    enqueue_lot(user, discoveries.job_discover, True)
    return site.send(200, {"ok": True})


def sync(site, user):
    fid = text(site.json_body(), "id")
    if not _followed(user, fid):
        return site.send(404, {"error": tr("playlist introuvable")})
    enqueue_lot(user, playlists_follow.job_playlist_sync, fid, True)
    return site.send(200, {"ok": True})


def unfollow(site, user):
    f = _followed(user, text(site.json_body(), "id"))
    if not f:
        return site.send(404, {"error": tr("playlist introuvable")})
    with FOLLOW.lock:
        f["off"] = "arrêt demandé"
        FOLLOW.save()
    return site.send(200, {"ok": True})


def _followed(user, fid):
    f = FOLLOW.data.get(fid)
    return f if f and f["user"] == user else None
