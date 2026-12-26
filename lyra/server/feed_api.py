"""Le fil de messages et les ajouts récents, avec les réponses de la personne."""
from .. import config
from ..i18n import tr
from ..jobs import arrivals, artist_follow, requests, work
from ..jobs.store import FEED, TRACK
from ..jobs.work import enqueue
from ..music import history, identify, pending
from .handler import text


def _cand_view(c):
    if not c:
        return None
    return {"artist": c.get("artist") or "", "title": c.get("title") or "",
            "album": c.get("album") or "", "cover": c.get("cover") or "",
            "link": identify.yt_link(c)}


def is_step(message):
    """Une étape (« J'écoute… », pause, file d'attente) : elle ne sert que pendant le travail."""
    first = message.split("\n")[0].strip()
    return first.startswith(("… ", "☕", "🕒", "⏳", "⬇️")) or first.endswith("…")


def feed_view(user):
    waiting = pending.load_pending()
    out = []
    for it in FEED.items(user):
        pid = None
        btns = []
        for b in it["buttons"]:
            data = b["data"]
            parts = data.split(":")
            cand = None
            if len(parts) >= 2 and parts[0] in ("ok", "no", "pk"):
                pid = parts[1]
                info = waiting.get(pid) or {}
                cands = info.get("candidates") or []
                if parts[0] == "pk" and len(parts) == 3:
                    k = int(parts[2])
                    cand = cands[k] if k < len(cands) else None
                elif parts[0] == "ok" and not info.get("predl") and cands:
                    cand = cands[0]
            btns.append({"text": b["text"], "data": data,
                         "cand": _cand_view(cand)})
        active = bool(pid and pid in waiting and not it.get("used"))
        choice = any(b["data"][:3] in ("ok:", "no:", "pk:") for b in it["buttons"])
        n_c = len((waiting.get(pid) or {}).get("candidates") or []) if pid else 0
        if active and n_c >= 2:
            btns.append({"text": tr("⬇️ Tout prendre ({n_c})", n_c=n_c), "data": f"all:{pid}",
                         "cand": None})
        artist = None
        if it.get("kind") == "artist":
            ex = it.get("extra") or {}
            artist = {"name": ex.get("name"), "cover": ex.get("cover"),
                      "sub": ex.get("sub"), "album": bool(ex.get("album")),
                      "can_title": bool(ex.get("query")),
                      "alts": [a.get("name") for a in ex.get("alts") or []],
                      "follow": (None if ex.get("album") or not artist_follow.follow_key(ex)
                                 else (artist_follow.artist_followed(user, artist_follow.follow_key(ex)) or "")),
                      "channel": bool(ex.get("channel")),
                      "albums": [{k: a.get(k) for k in ("title", "year", "type", "cover")}
                                 for a in ex.get("albums") or []],
                      "tracks": [{k: t.get(k) for k in ("title", "album",
                                  "duration", "owned", "asked", "cover")}
                                 for t in ex.get("tracks") or []]}
        out.append({"id": it["id"], "ts": it["ts"], "text": it["text"],
                    "choice": choice,
                    "kind": it.get("kind", "bot"), "used": it.get("used"),
                    "artist": artist,
                    "step": it.get("kind") == "bot" and is_step(it["text"]),
                    "arrival": it.get("kind") == "bot" and it["text"].startswith("🎵"),
                    "buttons": btns if active else [],
                    # son inconnu : on attend un indice plutôt qu'un titre exact
                    "hint": bool(active and (waiting.get(pid) or {}).get("sound")),
                    "pid": pid if active else None})
    return out


def recent_view(user):
    admin = user in config.ADMINS
    lst = [e for e in history.load_added() if not e.get("undone") and (admin or e.get("user") == user)]
    out = []
    for e in lst[-30:][::-1]:
        out.append({"id": e["id"], "artist": e.get("artist"),
                    "title": e.get("title"), "ts": e["ts"], "ago": history.ago(e["ts"]),
                    "name": e.get("user"), "mine": e.get("user") == user,
                    "status": arrivals.added_status(e), "sid": (TRACK.data.get(e["id"]) or {}).get("sid")})
    return out


def feed(site, user):
    return site.send(200, {"items": feed_view(user), "queue": work.busy_info(user)})


def recent(site, user):
    return site.send(200, {"items": recent_view(user)})


def _own_item(user, mid):
    for it in feed_view(user):
        if it["id"] == mid:
            return it
    return None


def action(site, user):
    b = site.json_body()
    it = _own_item(user, b.get("id"))
    data = b.get("data") or ""
    if not it or data not in {x["data"] for x in it["buttons"]}:
        return site.send(409, {"error": tr("Déjà traité ou expiré.")})
    btn = next(x for x in it["buttons"] if x["data"] == data)
    c = btn.get("cand")
    label = (f"{c['artist']} — {c['title']}" if c and not data.startswith("no:")
             else btn["text"])
    FEED.mark_used(user, it["id"], label)   # boutons grisés tout de suite
    enqueue(user, requests.job_action, data, it["id"], label)
    return site.send(200, {"ok": True})


def correct(site, user):
    b = site.json_body()
    it = _own_item(user, b.get("id"))
    title = text(b, "text")
    if not it or not it.get("pid"):
        return site.send(409, {"error": tr("Déjà traité ou expiré.")})
    if not title or len(title) > 300:
        raise ValueError(tr("titre invalide"))
    FEED.mark_used(user, it["id"], f"✏️ {title}")
    enqueue(user, requests.job_correct, it["pid"], title, it["id"])
    return site.send(200, {"ok": True})


def undo(site, user):
    rid = text(site.json_body(), "id")
    if rid not in {e["id"] for e in recent_view(user)}:
        return site.send(403, {"error": tr("Tu ne peux retirer que tes ajouts.")})
    enqueue(user, requests.job_undo, rid)
    return site.send(200, {"ok": True})
