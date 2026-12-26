"""Les découvertes : reprises après un redémarrage, et jamais retirées à quelqu'un qui s'en sert."""
import time

import pytest

from lyra import config, navidrome
from lyra.jobs import discoveries, song_use, user_library
from lyra.music import discover, history, pace, pipeline

OLD = time.time() - (config.DISCOVER_KEEP_DAYS + 5) * 86400


class Server:
    """Un Navidrome : playlists {id: [morceaux]}, écoutes {(compte, morceau): réponse de getSong}, comptes."""
    def __init__(self):
        self.lists, self.songs, self.users = {}, {}, [{"userName": "admin"}, {"userName": "lea"}, {"userName": "tom"}]
        self.down = False

    def native(self, method, path, *a, **k):
        if self.down:
            raise OSError("panne")
        if path.startswith("/api/user"):
            return self.users
        if "/tracks" in path:
            return [{"mediaFileId": x} for x in self.lists[path.split("/")[3]]]
        return [{"id": x} for x in self.lists]

    def user_call(self, user, endpoint, id):
        assert endpoint == "getSong"
        return {"song": self.songs.get((user, id), {})}

    def call(self, endpoint, id):
        return self.user_call("admin", endpoint, id)


@pytest.fixture
def server(stores, monkeypatch):
    s = Server()
    monkeypatch.setattr(navidrome, "native", s.native)
    monkeypatch.setattr(navidrome, "call", s.call)
    monkeypatch.setattr(user_library, "user_call", s.user_call)
    stores.DISC.data["lea"] = {"pid": "decouvertes", "week": "2026-W01", "seen": [], "items": [
        {"key": "k", "artist": "Zaz", "title": "T", "rid": "r", "sid": "s", "ts": OLD, "week": "2026-W01"}]}
    s.lists["decouvertes"] = ["s"]
    monkeypatch.setattr(history, "do_undo", lambda rid: (True, "🗑 Retiré"))
    return s


def cleaned(stores):
    """Ce que le ménage a décidé : "corbeille", "gardé", ou None (à revoir)."""
    discoveries.disc_cleanup("lea")
    it = stores.DISC.data["lea"]["items"][0]
    return it.get("gone") or ("gardé" if it.get("kept") else None)


def test_personne_ne_s_en_sert(server, stores):
    server.users.append({"userName": "jamais", "lastAccessAt": None})
    server.users.append({"userName": "ancien", "lastAccessAt": "2020-01-01T10:00:00Z"})
    assert cleaned(stores) == "corbeille"
    assert "retirée(s)" in stores.FEED.items("lea")[-1]["text"]


@pytest.mark.parametrize("user, song", [("tom", {"playCount": 1}), ("tom", {"starred": "2026"}),
                                        ("tom", {"userRating": 4}), ("admin", {"playCount": 2})])
def test_quelqu_un_l_ecoute_ou_l_aime(server, stores, user, song):
    server.songs[user, "s"] = song
    assert cleaned(stores) == "gardé"


def test_dans_la_playlist_de_quelqu_un(server, stores):
    server.lists["soiree de tom"] = ["autre", "s"]
    assert cleaned(stores) == "gardé"


def test_dans_le_doute_on_garde(server, stores):
    server.down = True                               # Navidrome ne répond pas
    assert cleaned(stores) is None
    server.down = False
    server.users.append({"userName": "Zoe", "lastAccessAt": "2099-01-01T10:00:00.123456789Z"})
    assert cleaned(stores) is None                   # compte dont on ne voit pas les écoutes, venu depuis
    server.users[-1] = {"userName": "Zoe"}
    assert cleaned(stores) is None                   # vieux Navidrome : on ne sait pas quand il est venu
    server.users.pop()
    stores.AUTOPL.data["tom"] = {"mix": "mix de tom", "top": "off"}
    server.lists["mix de tom"] = ["s"]
    assert cleaned(stores) is None                   # proposé à Tom cette semaine : on attend
    del server.lists["mix de tom"]
    assert cleaned(stores) == "corbeille"


def test_les_playlists_ne_sont_lues_qu_une_fois(server, monkeypatch):
    asked = []
    monkeypatch.setattr(navidrome, "native", lambda *a, **k: asked.append(a[1]) or server.native(*a, **k))
    use = song_use.SongUse()
    assert [use.check(x, OLD) for x in "abc"] == [False] * 3
    assert len(asked) == 2                           # les playlists, les comptes


# --- La recherche de la semaine ----------------------------------------------------
class Stop(BaseException):
    """Le serveur s'arrête net."""


@pytest.fixture
def week(stores, monkeypatch):
    """Une recherche de découvertes ; got : ce qui a été téléchargé ; stop : où tout s'arrête."""
    state = {"got": [], "stop": None}
    monkeypatch.setattr(user_library, "lib_songs", lambda u: [])
    monkeypatch.setattr(user_library, "user_playlists", lambda u: {"P": {}})
    monkeypatch.setattr(user_library, "make_playlist", lambda *a: ("P", "x"))
    monkeypatch.setattr(user_library, "set_playlist", lambda *a: None)
    monkeypatch.setattr(pace, "between", lambda: None)
    monkeypatch.setattr(discover, "discover_candidates", lambda songs, seed, exclude: [
        {"key": f"k{i}", "artist": f"A{i}", "title": f"T{i}", "because": "Zaz"}
        for i in range(40) if f"k{i}" not in exclude])

    def process(user, artist, title, **k):
        if len(state["got"]) == state["stop"]:
            raise Stop
        state["got"].append(title)
        history.record_added(user, {"artist": artist, "title": title}, "x")
        return "ok"
    monkeypatch.setattr(pipeline, "process_track", process)
    return state


def test_reprend_apres_un_redemarrage(week, stores):
    week["stop"] = 5
    with pytest.raises(Stop):
        discoveries.job_discover("lea")
    stores.DISC.data = stores.Store(stores.DISC.path).data             # seul le disque est resté
    assert len(stores.DISC.data["lea"]["items"]) == 5
    week["stop"] = None
    discoveries.job_discover("lea")
    assert len(week["got"]) == len(set(week["got"])) == config.DISCOVER_WEEKLY
    assert len(stores.DISC.data["lea"]["items"]) == config.DISCOVER_WEEKLY
    discoveries.job_discover("lea")                                    # une fois par semaine
    assert len(week["got"]) == config.DISCOVER_WEEKLY


def test_un_refus_ne_condamne_pas_le_titre(week, stores, monkeypatch):
    def refused(*a, **k):
        raise pace.Off()
    monkeypatch.setattr(pipeline, "process_track", refused)
    with pytest.raises(pace.Off):
        discoveries.job_discover("lea")
    assert stores.DISC.data["lea"]["seen"] == [] and not stores.DISC.data["lea"].get("done")
