"""Pochettes des playlists (Navidrome 0.61 ou plus), dessinées par music/playlist_cover.py.

Playlists de Lyrathek et des comptes : collage de leurs pochettes. Playlists importées :
pochette d'origine. Une pochette posée à la main n'est jamais écrasée.
"""
import hashlib
import io
import json
import secrets
import time
import urllib.error
import urllib.request
from datetime import datetime

from .. import config, i18n, navidrome
from ..i18n import tr
from ..music import playlist_cover, playlist_sources, webpage
from . import user_library
from .store import AUTOPL, COVERS, DISC, FETES, FOLLOW, TOKENS, lang_of

_TOO_OLD = {"yes": False}             # Navidrome ne connaît pas les pochettes de playlists


def set_cover(pid, data, ctype="image/jpeg"):
    """Pose l'image sur la playlist (en admin : permis pour toutes les playlists)."""
    if _TOO_OLD["yes"]:
        return False
    bd = "lyra" + secrets.token_hex(8)
    ext = "png" if "png" in ctype else "jpg"
    body = (f"--{bd}\r\nContent-Disposition: form-data; name=\"image\"; "
            f"filename=\"cover.{ext}\"\r\nContent-Type: {ctype}\r\n\r\n").encode() \
        + data + f"\r\n--{bd}--\r\n".encode()
    try:
        navidrome.native("POST", f"/api/playlist/{pid}/image", body,
                         {"Content-Type": f"multipart/form-data; boundary={bd}"})
        return True
    except urllib.error.HTTPError as e:
        if e.code in (404, 405):
            _TOO_OLD["yes"] = True
            print("[pochettes] Navidrome trop ancien (pochettes de playlists : "
                  "version 0.61 ou plus) -> rien à faire", flush=True)
        else:
            print(f"[pochettes] {pid} : HTTP {e.code}", flush=True)
        return False


def playlist_info(pid):
    try:
        return navidrome.native("GET", f"/api/playlist/{pid}", timeout=15) or None
    except Exception:
        return None


def cover_md5(pid):
    """Empreinte de la pochette actuelle de la playlist (ou None)."""
    try:
        with navidrome.admin_call("getCoverArt", id=f"pl-{pid}") as r:
            if not (r.headers.get("Content-Type") or "").startswith("image/"):
                return None
            return hashlib.md5(r.read()).hexdigest()
    except Exception:
        return None


def _img_from_url(url):
    req = urllib.request.Request(url, headers={"User-Agent": webpage.UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        ctype = (r.headers.get("Content-Type") or "").split(";")[0]
        data = r.read(9 * 1024 * 1024 + 1)
    if not ctype.startswith("image/") or len(data) > 9 * 1024 * 1024:
        raise ValueError(tr("pas une image ({ctype})", ctype=ctype))
    return data, ctype


def _cover_tag(pid):
    v = COVERS.data.get(pid)
    return v if isinstance(v, dict) else ({"tag": v} if v else None)


def playlist_tracks(pid, owner=None):
    """Morceaux d'une playlist : [{art, artist, genre}] (art = id de pochette)."""
    try:
        items = navidrome.native("GET", f"/api/playlist/{pid}/tracks?_start=0&_end=400") or []
        return [{"art": f"al-{t['albumId']}" if t.get("albumId") else f"mf-{t.get('mediaFileId')}",
                 "artist": t.get("albumArtist") or t.get("artist") or "",
                 "genre": t.get("genre") or ""} for t in items]
    except Exception:
        pass
    if owner and owner in TOKENS.data:
        try:
            pl = user_library.user_call(owner, "getPlaylist", id=pid).get("playlist") or {}
            return [{"art": e.get("coverArt") or e.get("albumId"), "artist": e.get("artist") or "",
                     "genre": e.get("genre") or ""} for e in pl.get("entry") or []]
        except Exception:
            pass
    return None


def _pick_art(tracks, n=4):
    """Les pochettes les plus présentes, un artiste différent par case si possible."""
    count, first, who = {}, {}, {}
    for i, t in enumerate(tracks):
        a = t.get("art")
        if not a:
            continue
        count[a] = count.get(a, 0) + 1
        first.setdefault(a, i)
        who.setdefault(a, (t.get("artist") or "").lower())
    order = sorted(count, key=lambda a: (-count[a], first[a]))
    out, seen = [], set()
    for a in order:                              # 1er passage : artistes différents
        if who[a] not in seen:
            out.append(a)
            seen.add(who[a])
        if len(out) == n:
            return out
    for a in order:
        if a not in out:
            out.append(a)
        if len(out) == n:
            break
    return out


def _art_images(arts):
    from PIL import Image
    ims = []
    for a in arts:
        try:
            with navidrome.admin_call("getCoverArt", id=a, size=600) as r:
                if (r.headers.get("Content-Type") or "").startswith("image/"):
                    ims.append(Image.open(io.BytesIO(r.read())).convert("RGB"))
        except Exception:
            continue
    return ims


def cover_one(pid, kind, owner=None, name=None, badge=None):
    """Pose / met à jour la pochette d'une playlist.
    kind : ("url", adresse) playlist importée (une fois) · clé d'une playlist de
    Lyrathek (« top », « noel »…) · "user" pour une playlist faite par un compte.
    Collage des pochettes des morceaux, refait quand le contenu change (au plus
    une fois par jour) ; une pochette posée à la main n'est jamais écrasée."""
    if not pid or _TOO_OLD["yes"]:
        return False
    rec = _cover_tag(pid)
    if rec and rec.get("tag") == "manual":
        return False
    i18n.set_lang(lang_of(owner))
    try:
        if isinstance(kind, tuple):              # playlist importée
            if rec:
                return False
            data, ctype = _img_from_url(kind[1])
            new = {"tag": "source"}
        else:
            tracks = playlist_tracks(pid, owner)
            if tracks is None:
                return False
            arts = _pick_art(tracks)
            if not arts:
                return False                     # playlist vide : on attend
            sig = hashlib.md5(json.dumps([playlist_cover.DESIGN, kind, name, badge, arts]).encode()).hexdigest()
            if rec and rec.get("sig") == sig:
                return False                     # rien n'a changé
            if rec and time.time() - rec.get("ts", 0) < 86400 and rec.get("name") == name:
                return False                     # contenu changé : au plus 1 fois / jour
            if rec and rec.get("md5"):
                cur = cover_md5(pid)
                if cur and cur != rec["md5"]:    # quelqu'un l'a changée à la main
                    with COVERS.lock:
                        COVERS.data[pid] = {"tag": "manual"}
                        COVERS.save()
                    return False
            ims = _art_images(arts)
            if kind == "user":
                cols = playlist_cover.mood_colors(name or "", [t["genre"] for t in tracks], ims)
                data = playlist_cover.render_mix(ims, name or "Playlist", colors=cols)
            else:
                data = playlist_cover.lyra_mix(kind, ims, badge=badge)
            ctype = "image/jpeg"
            new = {"tag": kind, "sig": sig, "name": name, "ts": time.time(),
                   "md5": hashlib.md5(data).hexdigest()}
        if not set_cover(pid, data, ctype):
            return False
        with COVERS.lock:
            COVERS.data[pid] = new
            COVERS.save()
        print(f"[pochettes] {pid} : {new['tag']}" + (f" « {name} »" if name else ""), flush=True)
        return True
    except Exception as e:
        print(f"[pochettes] {pid} ({kind}) : {e}", flush=True)
        return False


def _all_playlists():
    """Toutes les playlists (API native, vue admin) + celles des comptes
    connectés au site. [{id, name, uploadedImage?, owner?}]"""
    out, before = {}, list(COVERS.data)
    try:
        for p in navidrome.native("GET", "/api/playlist?_start=0&_end=100000") or []:
            out[p["id"]] = p
        if out:                                  # playlists supprimées : leur fiche ne sert plus
            _forget_covers([pid for pid in before if pid not in out])
    except Exception as e:
        print(f"[pochettes] liste des playlists : {e}", flush=True)
    for user in list(TOKENS.data):
        try:
            for pid, p in user_library.user_playlists(user).items():
                out.setdefault(pid, {"id": pid, "name": p.get("name"), "_sub": True})
                out[pid]["_owner"] = user
        except Exception:
            pass
    return list(out.values())


def _forget_covers(pids):
    if pids:
        with COVERS.lock:
            for pid in pids:
                COVERS.data.pop(pid, None)
            COVERS.save()


def covers_pass():
    """Pochettes de toutes les playlists (voir cover_one)."""
    if _TOO_OLD["yes"]:
        return
    lyra = set()
    for user, mine in list(AUTOPL.data.items()):
        for key, pid in (mine or {}).items():
            if pid and pid != "off":
                lyra.add(pid)
                cover_one(pid, key, owner=user)
    wk = datetime.now(config.timezone()).isocalendar()[1]
    for user, d in list(DISC.data.items()):
        if d.get("pid"):
            lyra.add(d["pid"])
            if not d.get("off"):
                cover_one(d["pid"], "discover", owner=user, badge=f"S{wk:02d}")
    for key, st in list(FETES.data.items()):
        if st.get("pid"):
            lyra.add(st["pid"])
            cover_one(st["pid"], key, owner=st.get("owner"), badge=st.get("tag"))
    for fid, f in list(FOLLOW.data.items()):
        if not f.get("pid"):
            continue
        lyra.add(f["pid"])
        if f.get("off") or f["pid"] in COVERS.data:
            continue
        if not f.get("cover") and time.time() - f.get("cover_ts", 0) > 86400:    # un essai par jour
            f["cover"], f["cover_ts"] = playlist_sources.source_cover(f), time.time()
            with FOLLOW.lock:
                FOLLOW.save()
        if f.get("cover"):
            cover_one(f["pid"], ("url", f["cover"]))
    if _TOO_OLD["yes"]:
        return
    for p in _all_playlists():
        pid, name = p["id"], (p.get("name") or "").strip()
        if pid in lyra:
            continue
        owner = p.get("_owner") or p.get("ownerName")
        if name == config.PLAYLIST_NAME:
            cover_one(pid, "demandes", owner=owner)
            continue
        if pid not in COVERS.data:
            info = p if not p.get("_sub") else (playlist_info(pid) or {})
            if info.get("uploadedImage"):        # pochette déjà posée à la main
                with COVERS.lock:
                    COVERS.data[pid] = {"tag": "manual"}
                    COVERS.save()
                continue
        cover_one(pid, "user", owner=owner, name=name)


def covers_loop():
    time.sleep(90)
    while True:
        try:
            covers_pass()
        except Exception as e:
            print(f"[pochettes] {e}", flush=True)
        time.sleep(900)
