"""Mode artiste : « Angèle » -> une carte avec tous ses morceaux et ses albums."""
import re
from difflib import SequenceMatcher

from .. import config, navidrome
from ..i18n import tr
from ..music import sources
from ..music.smart_search import by_artist, norm
from ..music.ytmusic import ytm
from . import batches
from .store import FEED
from .work import job

ARTIST_LIST = 300                    # morceaux listés au plus pour un artiste


def thumb(lst):
    return (lst or [{}])[-1].get("url") if lst else None


def compact(s):
    return norm(s).replace(" ", "")


def find_artist(text):
    """Le texte est-il un nom d'artiste YouTube Music ? Exact, ou mal écrit
    mais proche (« linkin parc », « angel » -> Angèle) : on le dit sur la carte
    et on propose les autres artistes proches (« Pas lui ? »). Pas de faux
    positif sur les recherches de titre : « Balance ton quoi » ou « Ordinary
    Kid selfish girl » restent des recherches de titre (et la carte garde le
    bouton « Je cherchais un titre »)."""
    yt = ytm()
    t = text.strip()
    if (not yt or not t or len(t) > 60 or sources.URL_RE.search(t)
            or re.search(r"\s[-–—]\s", t) or len(t.split()) > 6):
        return None
    try:
        res = yt.search(t, filter="artists", limit=6) or []
    except Exception as e:
        print(f"[web] recherche artiste : {e}", flush=True)
        return None
    arts = []
    for r in res:
        name = r.get("artist") or r.get("title") or ""
        if r.get("browseId") and name and r["browseId"] not in {a["browseId"] for a in arts}:
            arts.append({"name": name, "browseId": r["browseId"],
                         "cover": thumb(r.get("thumbnails")),
                         "sim": SequenceMatcher(None, compact(t), compact(name)).ratio()})
    if not arts:
        return None
    want = norm(t)
    exact = next((a for a in arts if norm(a["name"]) == want), None)
    if exact:
        best, typo = exact, False
    else:
        # faute de frappe : YouTube Music corrige souvent tout seul ; on exige
        # quand même une vraie ressemblance (et 4 lettres au moins)
        best = max(arts, key=lambda a: a["sim"])
        n = len(compact(t))                  # mot court : plus exigeant
        if n < 4 or best["sim"] < (0.85 if n < 7 else 0.75):    # (« numb » ≠ « Numb.er »)
            return None
        typo = True
    alts = [{"name": a["name"], "browseId": a["browseId"], "cover": a["cover"]}
            for a in arts if a is not best and a["sim"] >= 0.5][:3]
    return {"name": best["name"], "browseId": best["browseId"], "cover": best["cover"],
            "typo": typo, "alts": alts}


def artist_tracks(art):
    yt = ytm()
    a = yt.get_artist(art["browseId"])
    songs = a.get("songs") or {}
    raw = []
    if songs.get("browseId"):                       # liste complète
        try:
            raw = yt.get_playlist(songs["browseId"], limit=ARTIST_LIST).get("tracks") or []
        except Exception as e:
            print(f"[web] liste complète impossible ({e}) -> top titres", flush=True)
    if not raw:
        raw = songs.get("results") or []
    out, seen = [], set()
    for r in raw:
        vid, title = r.get("videoId"), (r.get("title") or "").strip()
        if not vid or not title:
            continue
        key = norm(title)
        if key in seen:
            continue
        seen.add(key)
        alb = r.get("album")
        out.append({"videoId": vid, "title": title,
                    "artist": ", ".join(x["name"] for x in (r.get("artists") or [])
                                        if x.get("name")) or art["name"],
                    "album": (alb.get("name") if isinstance(alb, dict) else alb) or None,
                    "cover": thumb(r.get("thumbnails")),
                    "duration": r.get("duration") or ""})
    return out[:ARTIST_LIST], thumb(a.get("thumbnails")) or art.get("cover"), a


def owned_titles(artist):
    """Titres (normalisés) de cet artiste déjà dans Navidrome, en 1 appel."""
    try:
        res = navidrome.call("search3", query=artist, songCount=500,
                             artistCount=0, albumCount=0)
    except Exception as e:
        print(f"[web] Navidrome : {e}", flush=True)
        return set()
    want = norm(artist)
    return {norm(s.get("title")) for s in (res.get("searchResult3") or {}).get("song") or []
            if by_artist(want, s.get("artist"))}


def offer_artist(user, text):
    art = find_artist(text)
    if not art:
        return False
    return show_artist(user, art, text)


@job
def show_artist(user, art, text):
    FEED.add(user, tr("🎤 {name} : je cherche ses morceaux…", name=art['name']))
    try:
        tracks, cover, raw = artist_tracks(art)
    except Exception as e:
        print(f"[web] artiste {art['name']} : {e}", flush=True)
        return False                                  # -> recherche normale
    if not tracks:
        return False
    have = owned_titles(art["name"])
    for t in tracks:
        t["owned"] = norm(t["title"]) in have
    n_own = sum(t["owned"] for t in tracks)
    FEED.add(user, tr("🎤 {name} : {n} morceau(x) ({n_own} déjà dans Lyrathek).",
                      name=art['name'], n=len(tracks), n_own=n_own),
             kind="artist",
             extra={"name": art["name"], "cover": cover, "query": text,
                    "browseId": art["browseId"], "alts": art.get("alts") or [],
                    "sub": tr("pour « {query} »", query=text.strip()) if art.get("typo") else None,
                    "tracks": tracks, "albums": artist_albums(raw)})
    return True


def artist_albums(a):
    """Albums et EP de l'artiste (liste complète si YouTube Music la donne)."""
    sec = a.get("albums") or {}
    raw = sec.get("results") or []
    if sec.get("browseId") and sec.get("params"):
        try:
            raw = ytm().get_artist_albums(sec["browseId"], sec["params"]) or raw
        except Exception as e:
            print(f"[web] albums complets impossibles ({e})", flush=True)
    out = []
    for r in raw:
        if not r.get("browseId") or not r.get("title"):
            continue
        out.append({"title": r["title"], "browseId": r["browseId"],
                    "year": str(r.get("year") or ""),
                    "type": r.get("type") or tr("Album"),
                    "cover": thumb(r.get("thumbnails"))})
    return out[:60]


@job
def job_album(user, mid, k, album=None, name=None):
    """Ouvre un album : nouvelle liste de titres à cocher (même interface). Sans `album`
    (file écrite par la 0.4.1 ou avant), on le relit sur la carte."""
    if not album:
        ex = (FEED.get(user, mid) or {}).get("extra") or {}
        albums, name = ex.get("albums") or [], ex.get("name")
        if not (0 <= k < len(albums)):
            FEED.add(user, tr("⚠️ Album introuvable."))
            return
        album = albums[k]
    al = album
    alb = ytm().get_album(al["browseId"])
    cover = thumb(alb.get("thumbnails")) or al.get("cover")
    artist = ", ".join(x["name"] for x in (alb.get("artists") or [])
                       if x.get("name")) or name or ""
    tracks = []
    for r in alb.get("tracks") or []:
        if not r.get("videoId") or not r.get("title"):
            continue
        tracks.append({"videoId": r["videoId"], "title": r["title"],
                       "artist": ", ".join(x["name"] for x in (r.get("artists") or [])
                                           if x.get("name")) or artist,
                       "album": alb.get("title") or al["title"], "cover": cover,
                       "duration": r.get("duration") or ""})
    if not tracks:
        FEED.add(user, tr("⚠️ Aucun titre lisible dans « {title} ».", title=al['title']))
        return
    have = owned_titles(name or artist)
    for t in tracks:
        t["owned"] = norm(t["title"]) in have
    FEED.add(user, tr("📀 {title} — {n} titre(s)", title=al['title'], n=len(tracks)),
             kind="artist",
             extra={"name": al["title"], "sub": f"{al.get('type') or 'Album'} · "
                    f"{name or artist}{' · ' + al['year'] if al.get('year') else ''}",
                    "cover": cover, "query": None, "tracks": tracks,
                    "albums": [], "album": True})


@job
def job_artist(user, mid, picks, card=None):
    """Télécharge les titres cochés : card["tracks"]. Sans `card` (file écrite par la
    0.4.1 ou avant), ce sont les titres `picks` de la carte, si elle est encore dans le fil."""
    if card is None:
        ex = (FEED.get(user, mid) or {}).get("extra")
        if not ex:
            FEED.add(user, tr("⚠️ Ce choix n'est plus en attente."))
            return
        tracks = ex.get("tracks") or []
        card = {"name": ex.get("name"), "tracks": [tracks[k] for k in picks if 0 <= k < len(tracks)]}
    chosen = [t for t in card["tracks"] if not t.get("owned")]
    if not chosen:
        FEED.add(user, tr("Rien à télécharger : tout est déjà dans Lyrathek 👌"))
        return
    if len(chosen) > config.ARTIST_MAX:
        FEED.add(user, tr("⚠️ {n} morceaux, je prends les {artist_max} premiers (plafond). "
                          "Redemande ensuite pour la suite.",
                          n=len(chosen), artist_max=config.ARTIST_MAX))
        chosen = chosen[:config.ARTIST_MAX]
    FEED.add(user, tr("⬇️ {name} : {n} morceau(x) en cours…", name=card["name"], n=len(chosen)))
    batches.take_many(user, [(c, None) for c in chosen], card["name"] or tr("Artiste"))
