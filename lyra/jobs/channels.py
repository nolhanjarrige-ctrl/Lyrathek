"""Chaînes YouTube (petits artistes absents de YouTube Music)."""
import json
import re
import subprocess

from .. import config
from ..i18n import tr
from ..music import title_tidy
from ..music.smart_search import norm
from . import artists
from .store import FEED

CHANNEL_RE = re.compile(r"(https?://(?:www\.|m\.)?youtube\.com/(?:@[\w.\-%]+|channel/UC[\w-]+|"
                        r"c/[\w.\-%]+|user/[\w.\-%]+))(?:/(?:videos|featured|shorts|streams))?/?"
                        r"(?:[?#]\S*)?(?:\s|$)")


def channel_videos(base):
    """(nom de la chaîne, avatar, [vidéos {videoId, url, title, artist, …}])
    — de la plus récente à la plus ancienne. Artiste/titre nettoyés comme
    pour un lien direct (« NOMAD   Titan » de « Nomad Off » -> NOMAD / Titan)."""
    out = subprocess.run([config.YTDLP, "--flat-playlist", "-J",
                          "--no-warnings", "--playlist-end", str(artists.ARTIST_LIST),
                          base.rstrip("/") + "/videos"],
                         capture_output=True, text=True, timeout=180)
    if out.returncode != 0:
        raise RuntimeError(tr("chaîne illisible"))
    data = json.loads(out.stdout)
    chan = (data.get("channel") or data.get("uploader") or data.get("title") or "")
    chan = re.sub(r"\s+-\s+(Videos|Vidéos)$", "", chan).strip() or tr("Chaîne YouTube")
    thumbs = data.get("thumbnails") or []
    avatar = next((t.get("url") for t in thumbs if "avatar" in (t.get("id") or "")), None) \
        or (thumbs[-1].get("url") if thumbs else None)
    vids = []
    for e in data.get("entries") or []:
        vid, title = e.get("id"), (e.get("title") or "").strip()
        if not vid or not title or title in ("[Private video]", "[Deleted video]"):
            continue
        if e.get("duration") and e["duration"] < 60:
            continue                              # extraits / shorts
        a, t = title_tidy.artist_and_title(e.get("uploader") or e.get("channel") or chan, title)
        d = int(e.get("duration") or 0)
        vids.append({"videoId": vid, "url": f"https://www.youtube.com/watch?v={vid}",
                     "title": t, "artist": a or chan, "album": None,
                     "cover": f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg",
                     "duration": f"{d // 60}:{d % 60:02d}" if d else ""})
    return chan, avatar, vids


def offer_channel(user, base):
    FEED.add(user, tr("📺 Je lis la chaîne YouTube…"))
    try:
        name, avatar, vids = channel_videos(base)
    except Exception as e:
        print(f"[web] chaîne {base} : {e}", flush=True)
        return False
    if not vids:
        return False
    names = {}
    for v in vids:
        names[v["artist"]] = names.get(v["artist"], 0) + 1
    main = max(names, key=names.get)
    have = artists.owned_titles(main)
    for v in vids:
        v["owned"] = norm(v["title"]) in have
    FEED.add(user, tr("📺 {name} : {n} vidéo(s) ({n_own} déjà dans Lyrathek).",
                      name=name, n=len(vids), n_own=sum(v['owned'] for v in vids)), kind="artist",
             extra={"name": name, "cover": avatar, "query": None, "channel": base,
                    "sub": tr("Chaîne YouTube"), "tracks": vids, "albums": []})
    return True
