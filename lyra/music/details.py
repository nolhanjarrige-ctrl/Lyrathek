"""Ce qui complète un morceau déjà identifié : date, genre, numéro de piste, artistes, ISRC (iTunes, Deezer).

Tout vient d'un résultat au titre et à l'artiste identiques, version comprise : la fiche de
« Titan » ne sert jamais à « Titan (slowed) ». Dans le doute, l'information manque, elle n'est pas fausse.
"""
import json
import re
import urllib.parse
import urllib.request

from .matching import base_title, norm, versions
from .smart_search import by_artist, main_artist

_SUFFIX = re.compile(r"\s+-\s+(single|ep)$", re.I)       # iTunes : « Titan - Single »
_AGAIN = re.compile(r"\b(best of|greatest|hits|essential|collection|edition|deluxe|remaster(ed)?|anniversary|live)\b", re.I)
_MANY = {"various artists", "multi interpretes", "varios artistas"}
_BANDS = ("earth, wind & fire", "crosby, stills", "emerson, lake", "blood, sweat", "peter, paul", "tyler, the creator")


def _get(url):
    try:
        with urllib.request.urlopen(url, timeout=8) as r:
            return json.loads(r.read().decode("utf-8")) or {}
    except Exception as e:
        print(f"[fiche] {urllib.parse.urlsplit(url).hostname} : {e}", flush=True)
        return {}


def _same(meta, artist, title):
    return (base_title(title) == base_title(meta["title"]) and versions(title) == versions(meta["title"])
            and by_artist(main_artist(meta["artist"]), artist))


def _album(name):
    return _SUFFIX.sub("", name or "").strip()


def _first_albums(found):
    """L'album d'origine avant les compilations et les rééditions, sinon dans l'ordre reçu."""
    return sorted(found, key=lambda f: bool(_AGAIN.search(f["album"])))


def _itunes(meta, q):
    found = []
    for r in _get(f"https://itunes.apple.com/search?term={q}&media=music&entity=song&limit=15").get("results") or []:
        many = norm(r.get("collectionArtistName")) in _MANY
        if not many and _same(meta, r.get("artistName"), r.get("trackName")):
            found.append({"album": _album(r.get("collectionName")), "date": (r.get("releaseDate") or "")[:10],
                          "genre": r.get("primaryGenreName"), "track": r.get("trackNumber"),
                          "disc": r.get("discNumber")})
    return _first_albums(found)


def _deezer(meta, q):
    found = []
    for r in _get(f"https://api.deezer.com/search?q={q}&limit=15").get("data") or []:
        if _same(meta, (r.get("artist") or {}).get("name"), r.get("title")):
            found.append({"album": _album((r.get("album") or {}).get("title")), "id": r.get("id"),
                          "album_id": (r.get("album") or {}).get("id"), "whole": r["artist"]["name"]})
    found = _first_albums(found)
    # Une seule fiche complète : celle du bon album, sinon la première
    best = next((x for x in found if norm(x["album"]) == norm(meta.get("album"))), found[0] if found else None)
    if not best or not best["id"]:
        return []
    t = _get(f"https://api.deezer.com/track/{best['id']}")
    genres = (_get(f"https://api.deezer.com/album/{best['album_id']}").get("genres") or {}).get("data") or [{}]
    return [{**best, "genre": genres[0].get("name"), "date": t.get("release_date"), "track": t.get("track_position"), "disc": t.get("disk_number"),
             "isrc": t.get("isrc"), "artists": [c["name"] for c in t.get("contributors") or [] if c.get("name")]}]


def split_artists(artist, whole=()):
    """« Angèle, Damso » -> les deux noms. `whole` : des noms connus en entier (« Tyler, The Creator »)."""
    artist = (artist or "").strip()
    if not artist or norm(artist) in {norm(w) for w in whole} or artist.lower().startswith(_BANDS):
        return [artist] if artist else []
    return list(dict.fromkeys(x.strip() for x in re.split(r",\s+|\s+(?:feat|ft)\.?\s+", artist) if x.strip()))


def look(meta, itunes=True):
    """Les tags à ajouter à {"artist", "title", "album"} : album, albumartist, artists, date, genre,
    tracknumber, discnumber, isrc. Seulement ceux qu'on a trouvés. `itunes=False` : pour une
    longue série, iTunes refuse au-delà d'une vingtaine de demandes par minute."""
    if not (meta.get("artist") and meta.get("title")):
        return {}
    names = split_artists(meta["artist"])
    q = urllib.parse.quote(f"{names[0]} {meta['title']}")
    found = (_itunes(meta, q) if itunes else []) + _deezer(meta, q)
    names = split_artists(meta["artist"], [f["whole"] for f in found if f.get("whole")])
    more = next((f["artists"] for f in found if f.get("artists")), [])
    # Deezer connaît parfois un invité de plus ; il ne remplace jamais ce qui a été identifié
    ours = {norm(n): n for n in names}
    if ours.keys() <= {norm(n) for n in more}:
        # … ni l'écriture des noms : « NOMAD » et « Nomad » feraient deux artistes
        names = sorted((ours.get(norm(n), n) for n in more), key=lambda n: n != names[0])
    out = {"albumartist": names[0], "artists": names}
    dates = sorted(f["date"] for f in found if re.match(r"(19|20)\d\d", f.get("date") or ""))
    out["date"] = dates[0] if dates else None                    # la première sortie, pas la réédition
    for key in ("genre", "isrc"):
        out[key] = next((f[key] for f in found if f.get(key)), None)
    # Un numéro de piste n'a de sens que dans SON album
    album = norm(meta.get("album"))
    on = next((f for f in found if f["album"] and (not album or norm(f["album"]) == album)), None)
    if on:
        own = meta["title"] if norm(on["album"]) == norm(meta["title"]) else on["album"]
        out.update(album=meta.get("album") or own, tracknumber=on.get("track"), discnumber=on.get("disc"))
    return {k: v if isinstance(v, list) else str(v) for k, v in out.items() if v}
