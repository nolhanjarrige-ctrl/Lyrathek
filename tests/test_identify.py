"""Identifier le bon morceau, avec un faux YouTube Music, un faux iTunes et un faux Deezer."""
import io
import json

import pytest

from lyra.music import identify, owned, smart_search, tags

COVER = "https://a.mzstatic.com/100x100bb.jpg"


@pytest.fixture
def world(monkeypatch):
    """world.ytm, world.itunes : ce que ces sites connaissent, en (artiste, titre)."""
    class World:
        ytm, itunes = [], []

    def itunes(url, **_k):
        found = [{"artistName": a, "trackName": t, "artworkUrl100": COVER} for a, t in World.itunes]
        return io.BytesIO(json.dumps({"results": found if "itunes" in str(url) else [], "data": []}).encode())

    def search(q, flt, _limit=20):
        if flt == "artists":
            return [{"artist": a} for a, _ in World.ytm if smart_search.norm(a) == smart_search.norm(q)]
        return [{"videoId": f"video{i:06}", "title": t, "artists": [{"name": a}]} for i, (a, t) in enumerate(World.ytm)]
    monkeypatch.setattr(identify.urllib.request, "urlopen", itunes)
    monkeypatch.setattr(smart_search, "_search", search)
    monkeypatch.setattr(identify, "ytm", lambda: object() if World.ytm else None)
    monkeypatch.setattr(tags, "ytm", lambda: None)
    monkeypatch.setattr(owned, "taste_bonus", lambda *a: 0)
    return World


def test_un_autre_artiste_n_est_pas_verifie(world, monkeypatch):
    world.itunes = [("Sophie Simmons", "Selfish")]
    assert identify.itunes_lookup("Ordinary Kid", "Selfish") is None
    assert identify.resolve_metadata("Ordinary Kid", "Selfish") is None
    monkeypatch.setattr(tags.cover_art, "try_url", lambda url, *a: url)
    assert tags.find_cover("x.mp3", {"artist": "Ordinary Kid", "title": "Selfish"}) == (None, None)


@pytest.mark.parametrize("artist, title", [
    ("Beyonce", "Halo"), ("BEYONCÉ", "HALO"), ("Beyoncé, Jay-Z", "Halo"), (None, "Halo"), ("LyricsHub", "Beyoncé Halo")])
def test_le_bon_artiste_est_verifie(world, artist, title):
    world.itunes = [("Beyoncé", "Halo")]
    assert identify.itunes_lookup(artist, title)["artist"] == "Beyoncé"


@pytest.mark.parametrize("artist, title", [
    ("Queen", "Bohemian Rhapsody - Remastered 2011"), ("Kendrick Lamar", "Wesley's Theory / For Free"),
    ("Woodkid", "Iron: Part 2"), ("Bohemian Rhapsody - Remastered 2011", "Queen")])
def test_un_titre_avec_un_separateur(world, artist, title):
    world.ytm = [("Queen", "Bohemian Rhapsody - Remastered 2011"), ("Kendrick Lamar", "Wesley's Theory / For Free"),
                 ("Woodkid", "Iron: Part 2")]
    got = identify.resolve_metadata(artist, title)
    assert got["sure"] and {got["artist"], got["title"]} == {artist, title}


def test_les_clients_youtube_resservent(monkeypatch):
    built = []

    class Client:
        def __init__(self):
            built.append(1)

        def search(self, *_a, **_k):
            return []
    monkeypatch.setattr(smart_search, "YTMusic", Client)
    monkeypatch.setattr(smart_search, "_local", smart_search.threading.local())
    for _ in range(20):
        smart_search.find_track("selfish girl ordinary kid")
    assert len(built) <= smart_search._POOL._max_workers
