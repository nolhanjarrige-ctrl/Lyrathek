"""Le lecteur du site : la bibliothèque, telle que Navidrome la montre à ce compte.

`call(endpoint, **paramètres)` appelle l'API Subsonic au nom du compte : ses playlists, ses
favoris et ses écoutes sont les mêmes ici et dans son application.
"""
PAGE = 60                           # albums envoyés à la fois


def _list(box, *keys):
    for key in keys:
        box = (box or {}).get(key)
    return box or []


def song(s):
    return {"id": s["id"], "title": s.get("title") or "?", "artist": s.get("artist") or "",
            "artistId": s.get("artistId"), "album": s.get("album") or "", "albumId": s.get("albumId"),
            "duration": s.get("duration") or 0, "cover": s.get("coverArt"), "star": bool(s.get("starred"))}


def _album(a):
    return {"id": a["id"], "name": a.get("name") or a.get("title") or "?", "artist": a.get("artist") or "",
            "artistId": a.get("artistId"), "year": a.get("year") or None, "cover": a.get("coverArt")}


def _artist(a):
    return {"id": a["id"], "name": a.get("name") or "?", "albums": a.get("albumCount") or 0,
            "cover": a.get("coverArt")}


def _albums(call, kind, size, offset=0):
    return [_album(a) for a in _list(call("getAlbumList2", type=kind, size=size, offset=offset),
                                     "albumList2", "album")]


def playlists(call, q):
    return {"playlists": [{"id": p["id"], "name": p.get("name") or "?", "count": p.get("songCount") or 0,
                           "owner": p.get("owner") or "", "cover": p.get("coverArt")}
                          for p in _list(call("getPlaylists"), "playlists", "playlist")]}


def home(call, q):
    """Ce qu'il faut pour l'accueil et la bibliothèque de gauche."""
    recent, latest, everyone = _albums(call, "recent", 12), _albums(call, "newest", 24), artists(call, q)["artists"]
    # Les artistes les plus écoutés, puis ceux qui ont le plus d'albums
    played = recent + _albums(call, "frequent", 24)
    heard = [a["artistId"] for a in played]
    rank = {aid: heard.index(aid) for aid in heard}
    top = sorted(everyone, key=lambda a: (rank.get(a["id"], len(heard)), -a["albums"]))[:12]
    # Navidrome n'a pas de photo de tous les artistes : la pochette d'un de leurs albums, à défaut
    covers = {a["artistId"]: a["cover"] for a in latest + played if a["cover"]}
    top = [{**a, "cover": a["cover"] or covers.get(a["id"])} for a in top]
    return {**playlists(call, q), "recent": recent, "newest": latest, "artists": top}


def newest(call, q):
    offset = max(0, int(q.get("offset") or 0))
    got = _albums(call, "newest", PAGE, offset)
    return {"albums": got, "next": offset + PAGE if len(got) == PAGE else None}


def albums(call, q):
    offset = max(0, int(q.get("offset") or 0))
    got = _albums(call, "alphabeticalByName", PAGE, offset)
    return {"albums": got, "next": offset + PAGE if len(got) == PAGE else None}


def artists(call, q):
    return {"artists": [_artist(a) for i in _list(call("getArtists"), "artists", "index") for a in _list(i, "artist")]}


def album(call, q):
    a = call("getAlbum", id=q["id"])["album"]
    return {"album": _album(a), "songs": [song(s) for s in _list(a, "song")]}


def artist(call, q):
    a = call("getArtist", id=q["id"])["artist"]
    return {"artist": _artist(a), "albums": [_album(x) for x in _list(a, "album")]}


def artist_songs(call, q):
    a = call("getArtist", id=q["id"])["artist"]
    return {"songs": [s for x in _list(a, "album")[:50] for s in album(call, {"id": x["id"]})["songs"]]}


def playlist(call, q):
    p = call("getPlaylist", id=q["id"])["playlist"]
    return {"name": p.get("name") or "?", "cover": p.get("coverArt"), "songs": [song(s) for s in _list(p, "entry")]}


def starred(call, q):
    return {"songs": [song(s) for s in _list(call("getStarred2"), "starred2", "song")]}


def random(call, q):
    return {"songs": [song(s) for s in _list(call("getRandomSongs", size=50), "randomSongs", "song")]}


def search(call, q):
    text = (q.get("q") or "").strip()[:200]
    if not text:
        return {"artists": [], "albums": [], "songs": []}
    r = call("search3", query=text, artistCount=6, albumCount=12, songCount=40).get("searchResult3") or {}
    return {"artists": [_artist(a) for a in _list(r, "artist")], "albums": [_album(a) for a in _list(r, "album")],
            "songs": [song(s) for s in _list(r, "song")]}


def one(call, q):
    return {"songs": [song(call("getSong", id=q["id"])["song"])]}


VIEWS = {"home": home, "playlists": playlists, "newest": newest, "albums": albums, "artists": artists,
         "album": album, "artist": artist, "artist-songs": artist_songs, "playlist": playlist,
         "starred": starred, "random": random, "search": search, "song": one}


def star(call, song_id, on):
    call("star" if on else "unstar", id=song_id)


def heard(call, song_id, done):
    """« En cours d'écoute », puis écoute comptée. Les découvertes écoutées sont ainsi gardées."""
    call("scrobble", id=song_id, submission="true" if done else "false")


def media(kind, q):
    """(endpoint, paramètres) du son ou d'une pochette."""
    if kind == "cover":
        size = int(q.get("size") or 0)
        return "getCoverArt", {"id": q["id"], "size": size if size in (96, 300, 600) else 300}
    # Le fichier tel quel ; en MP3 seulement si le navigateur n'a pas su le lire
    return "stream", {"id": q["id"], **({"format": "mp3", "maxBitRate": 256} if q.get("mp3") else {"format": "raw"})}
