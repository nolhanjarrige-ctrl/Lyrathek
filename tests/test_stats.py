import json
from datetime import datetime
from urllib.error import HTTPError

import pytest

from lyra import config, files, stats
from lyra.server import stats_api


def at(text):
    return int(datetime.fromisoformat(text).timestamp())


NOW = at("2026-12-20T12:00")


def song(sid, count, played="2026-12-19T21:10", artist="Zaz", title=None, **more):
    return {"id": sid, "playCount": count, "played": datetime.fromisoformat(played).astimezone().isoformat(),
            "artist": artist, "title": title or f"Titre {sid}", "album": f"Album {artist}", "duration": 120, **more}


def test_seules_les_nouvelles_ecoutes_comptent():
    assert stats.poll("lea", [song("1", 5), {"id": "2", "title": "Jamais"}], NOW) == 0    # reprise
    r = stats.view(["lea"], "month", NOW)
    assert r["listens"] == 1 and r["minutes"] == 2 and r["hours"][5][21] == 1             # la dernière, datée
    assert stats.view(["lea"], "all", NOW)["listens"] == 5
    assert stats.poll("lea", [song("1", 5)], NOW + 600) == 0
    assert stats.poll("lea", [song("1", 7, "2026-12-20T12:15")], NOW + 1200) == 2
    # compteur remis à zéro, puis repris ; morceau rangé ailleurs, donc sous un autre numéro
    assert stats.poll("lea", [song("1", 0)], NOW + 1800) == 0
    assert stats.poll("lea", [song("1b", 7, "2026-12-20T12:15", title="Titre 1")], NOW + 2400) == 0
    assert stats.poll("lea", [song("1b", 8, "2026-12-20T13:00", title="Titre 1")], NOW + 4000) == 1
    r = stats.view(["lea"], "week", NOW + 4000)
    assert [(t["id"], t["n"]) for t in r["tracks"]] == [("1b", 4)] and len(r["activity"]) == 7
    assert r["recent"][0]["ts"] == at("2026-12-20T13:00") and stats.view(["bob"], "all")["listens"] == 0


def test_bilan_de_l_annee():
    stats.poll("lea", [song("0", 3, "2025-05-01T10:00", "Stromae"), song("9", 0), song("8", 0)], NOW)
    for k, day in enumerate(("2026-03-01", "2026-03-02", "2026-03-03", "2026-07-14")):
        stats.poll("lea", [song("0", 3, "2025-05-01T10:00", "Stromae"), song("9", k + 1, f"{day}T20:00"),
                           *([song("8", 1, f"{day}T21:00", "Stromae")] if k == 3 else [])], NOW + k + 1)
    r = stats.view(["lea"], "2026", NOW)
    assert r["artists"] == [("Zaz", 4), ("Stromae", 1)] and r["years"] == [2026, 2025]
    assert r["best"] == {"day": "2026-07-14", "n": 2, "streak": 3, "new": 1}
    assert len(r["activity"]) == 12 and dict(map(tuple, r["activity"]))["2026-03"] == 3
    assert [stats.view(["lea"], "year", at(d))["activity"][0][0] for d in ("2026-12-31", "2026-02-01")] == \
        ["2026-01", "2025-03"]


def test_artiste_principal():
    name = stats.main_artist
    assert name({"artist": "Zaz, Till Lindemann"}) == name({"artist": "Zaz feat. Pablo"}) == "Zaz"
    assert name({"artist": "Tyler, The Creator"}) == "Tyler, The Creator"
    assert name({"artist": "A • B", "artists": [{"name": "A"}, {"name": "B"}]}) == "A" and name({}) == ""


def test_pays():
    answer = {"artists": [{"score": 100, "name": "Autre", "country": "US"},
                          {"score": 98, "name": "Кино", "country": "RU", "id": "x"}]}
    assert stats.look_up("Кино", lambda url: answer) == ("RU", "x")
    assert stats.look_up("東京事変", lambda url: answer) == stats.look_up("!!!", lambda url: answer) == (None, None)
    stats.poll("lea", [song("1", 1, artist="Кино"), song("2", 1)], NOW)
    assert set(stats.to_look_up()) == {"Кино", "Zaz"} and stats.view(["lea"], "all", NOW)["pending"] == 2
    stats.set_country("Кино", "RU")
    stats.set_country("Zaz", "XW")
    assert not stats.to_look_up()
    stats.set_country("Zaz", "fr", manual=True)
    stats.set_country("Zaz", "US")                       # MusicBrainz n'écrase pas un choix de l'admin
    r = stats.view(["lea"], "all", NOW)
    assert {c: x["n"] for c, x in r["countries"].items()} == {"RU": 1, "FR": 1} and r["pending"] == 0


def test_musicbrainz_occupe():
    stats.poll("lea", [song("1", 2), song("2", 1, artist="A/B")], NOW)
    calls, slept = [], []

    def get(url):
        calls.append(url)
        if len(calls) < 4 or "A%2FB" in url:
            raise HTTPError(url, 503 if len(calls) < 4 else 400, "", {}, None)
        return {"artists": [{"score": 100, "name": "Zaz", "country": "FR"}]}
    stats.fill(stats.to_look_up(), get, slept.append)
    assert [s for s in slept if s >= 5] == [5, 10, 20] and len(calls) == 5
    assert {a["name"]: a["country"] for a in stats.origins()} == {"Zaz": "FR", "A/B": None}


def test_prive_ou_public(monkeypatch):
    names = ["Zaz", "Stromae", "Angèle", "Skillet", "Air", "Justice"]
    stats.poll("lea", [song(str(k), 2, artist=a) for k, a in enumerate(names)], NOW)
    stats.poll("bob", [song(str(k), 1, artist=a) for k, a in enumerate(names[:5])], NOW)
    with pytest.raises(PermissionError):
        stats_api.stats_view("lea", "all", "bob")
    assert stats_api.stats_view("lea", "all", "all")["listens"] == 0 and stats_api.stats_view("lea", "all", "me")["alike"] == []
    stats.set_public("bob", True)
    r = stats_api.stats_view("lea", "all", "bob")
    assert r["listens"] == 5 and r["recent"] == [] and r["people"] == ["bob"] and not r["public"]
    assert stats_api.stats_view("lea", "all", "all")["listens"] == 5       # Léa n'y est pas
    assert [(x["user"], x["percent"]) for x in stats_api.stats_view("lea", "all", "")["alike"]] == [("bob", 91)]
    stats.forget("bob")
    assert not stats.public_users() and stats.view(["bob"], "all")["listens"] == 0


def test_carte():
    world = json.loads(files.find("/f/world.json")[0])
    assert {"FR", "JP", "XK"} <= set(world["paths"]) and {"SG", "MT"} <= set(world["dots"])
    assert config.ARTIST_COUNTRIES


def test_un_morceau_lu_deux_fois_dans_la_meme_liste():
    stats.poll("lea", [song("1", 3)], NOW)           # la bibliothèque a changé entre deux pages
    twice = song("1", 4, "2026-12-20T12:15")
    assert stats.poll("lea", [twice, dict(twice)], NOW + 1200) == 1
