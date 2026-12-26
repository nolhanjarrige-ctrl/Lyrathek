"""Playlists et artistes suivis, ajouts qui arrivent, pochettes : pannes, majuscules et fausses nouveautés."""
import time

import pytest

from lyra import navidrome
from lyra.jobs import (arrivals, artist_follow, artists, channels, covers, playlists_follow, suggestions,
                       user_library)
from lyra.music import filing, history, owned, pace, pipeline, playlist_sources
from lyra.server import playlists_api


# --- Playlists de Navidrome --------------------------------------------------------
class Lists:
    """Les playlists d'un Navidrome où le compte s'écrit « Lea » ; comme lui, createPlaylist sans
    morceau ne vide rien."""
    def __init__(self):
        self.lists = {}

    def __call__(self, user, endpoint, playlistId=None, id=None, name=None, songId=(), songIdToAdd=(),
                 songIndexToRemove=(), **k):
        if endpoint == "getPlaylists":
            return {"playlists": {"playlist": [{"id": i, "name": p["name"], "owner": "Lea"}
                                               for i, p in self.lists.items()]}}
        if endpoint == "getPlaylist":
            return {"playlist": {"entry": [{"id": x} for x in self.lists[id]["songs"]]}}
        if endpoint == "createPlaylist" and not playlistId:
            playlistId = f"p{len(self.lists)}"
            self.lists[playlistId] = {"name": name, "songs": []}
        songs = self.lists[playlistId]["songs"]
        songs[:] = [x for i, x in enumerate(list(songId) or songs) if i not in songIndexToRemove] + list(songIdToAdd)
        return {"playlist": {"id": playlistId}}


@pytest.fixture
def lists(stores, monkeypatch):
    fake = Lists()
    monkeypatch.setattr(user_library, "user_call", fake)
    return fake


def test_un_identifiant_avec_des_majuscules(lists, stores, monkeypatch):
    assert user_library.playlist_id("lea") == user_library.playlist_id("lea") == "p0"
    assert user_library.make_playlist("lea", "Mix", "")[1] == "Mix"
    assert user_library.make_playlist("lea", "Mix", "")[1] == "Mix (2)"
    stores.FOLLOW.data["f"] = {"user": "lea", "pid": "p1", "name": "Mix", "tracks": [["Zaz", "Je veux"]],
                               "ids": {}, "final": {}, "source": "deezer", "url": "", "created": 1}
    monkeypatch.setattr(user_library, "lib_songs", lambda u: [{"id": "s", "artist": "Zaz", "title": "Je veux"}])
    assert playlists_follow.rebuild("f") == 1 and lists.lists["p1"]["songs"] == ["s"]
    monkeypatch.setattr(playlists_api, "sharing_on", lambda u: False)
    view = playlists_api.playlists_view("lea")
    assert len(view["mine"]) == 3 and not view["others"]


def test_vider_une_playlist(lists):
    pid = user_library.playlist_id("lea")
    user_library.set_playlist("lea", pid, ["a", "b", "c"])
    user_library.set_playlist("lea", pid, [])
    user_library.set_playlist("lea", pid, [])
    assert lists.lists[pid]["songs"] == []


# --- Playlists suivies -----------------------------------------------------------------
def test_la_demande_d_un_autre_moment_n_est_pas_prise_pour_un_titre_de_la_playlist(stores, monkeypatch):
    def process(user, artist, title, **k):           # pendant l'attente, une demande de la même personne passe
        history.record_added(user, {"artist": "Autre", "title": "Demande"}, "x")
        return "owned"
    monkeypatch.setattr(pipeline, "process_track", process)
    monkeypatch.setattr(pace, "between", lambda: None)
    f = {"final": {}, "pid": "p"}
    playlists_follow.download_missing("lea", [("Zaz", "Je veux")], f, 5, "x")
    assert f["final"] == {} and stores.TRACK.data == {}


def test_une_playlist_incomplete_n_est_pas_relue_sans_fin(stores, monkeypatch):
    now, read = time.time(), []
    monkeypatch.setattr(user_library, "lib_songs", lambda u: read.append(u) or [])
    monkeypatch.setattr(playlists_follow, "rebuild", lambda fid, library: 0)
    f = {"user": "lea", "found": 1, "total": 2, "created": now - 9 * 86400, "synced": now, "tried": {"k": now - 9e5}}
    stores.FOLLOW.data["f"] = f
    arrivals.refresh_playlists()
    assert not read                                  # rien demandé depuis 3 jours : rien n'arrivera
    f["tried"]["k2"] = now - 60
    arrivals.refresh_playlists()
    assert read == ["lea"]


def test_le_suivi_des_vieux_ajouts_est_oublie(stores):
    stores.TRACK.data = {"vieux": {"sid": "1"}, "découverte": {"sid": "2"}}
    stores.DISC.data["lea"] = {"items": [{"rid": "découverte"}]}
    arrivals.prune()
    assert len(stores.TRACK.data) == 2               # historique vide ou illisible : on ne touche à rien
    history.record_added("lea", {"artist": "Zaz", "title": "Je veux"}, "x")
    new = history.load_added()[0]["id"]
    stores.TRACK.data[new] = {"sid": "3"}
    arrivals.prune()
    assert set(stores.TRACK.data) == {"découverte", new}


# --- Artistes suivis -------------------------------------------------------------------
class Music:
    """YouTube Music : 10 albums sur la page de l'artiste, `total` dans la liste complète."""
    total, down = 40, False

    def _albums(self, n):
        return [{"browseId": f"a{i}", "title": f"Album {i}"} for i in range(n)]

    def get_artist(self, _id):
        return {"albums": {"browseId": "b", "params": "p", "results": self._albums(10)}}

    def get_artist_albums(self, *a):
        if self.down:
            raise RuntimeError("HTTP 500")
        return self._albums(self.total)

    def get_album(self, bid):
        return {"title": bid, "tracks": [{"videoId": f"v-{bid}", "title": f"Titre {bid}"}]}


@pytest.fixture
def music(stores, monkeypatch):
    m = Music()
    m.got, m.fail = [], False

    def fetch(user, c):
        if m.fail:
            raise RuntimeError("HTTP Error 403")
        m.got.append(c["title"])
        return True
    monkeypatch.setattr(artist_follow, "ytm", lambda: m)
    monkeypatch.setattr(artists, "owned_titles", lambda name: set())
    monkeypatch.setattr(owned, "already_owned", lambda *a, **k: None)
    monkeypatch.setattr(filing, "fetch_candidate", fetch)
    monkeypatch.setattr(pace, "between", lambda: None)
    return m


def test_suivre_pendant_une_panne_ne_rapporte_pas_tout_le_catalogue(music, stores):
    music.down = True
    with pytest.raises(RuntimeError):
        artist_follow.artist_follow("lea", "Zaz", "b", None, 0)
    assert not stores.ARTFOL.data
    music.down = False
    fid, _ = artist_follow.artist_follow("lea", "Zaz", "b", None, 0)
    music.total = 41
    artist_follow.job_artist_check("lea", fid)
    assert music.got == ["Titre a40"]


def test_une_vieille_video_qui_revient_n_est_pas_nouvelle(music, stores, monkeypatch):
    vids = [f"v{i}" for i in range(305)]
    monkeypatch.setattr(channels, "channel_videos", lambda base: (
        "Zaz", None, [{"videoId": v, "title": v, "artist": "Zaz"} for v in vids[:300]]))
    fid, _ = artist_follow.artist_follow("lea", "Zaz", None, None, 0, channel="u")
    del vids[3:8]                                    # v300 et suivantes reviennent dans la liste
    vids.insert(0, "neuve")
    vids.insert(2, "programmée")
    artist_follow.job_artist_check("lea", fid)
    assert sorted(music.got) == ["neuve", "programmée"]


def test_une_nuit_de_panne_ne_fait_pas_perdre_une_sortie(music, stores):
    fid, _ = artist_follow.artist_follow("lea", "Zaz", "b", None, 0)
    music.total, music.fail = 41, True
    artist_follow.job_artist_check("lea", fid)
    assert "à réessayer" in stores.FEED.items("lea")[-1]["text"]
    said = len(stores.FEED.items("lea"))
    artist_follow.job_artist_check("lea", fid)
    assert len(stores.FEED.items("lea")) == said     # pas de message chaque nuit de panne
    music.fail = False
    artist_follow.job_artist_check("lea", fid)
    assert music.got == ["Titre a40"] and not stores.ARTFOL.data[fid]["queue"]


def test_on_renonce_a_un_titre_introuvable(music, stores):
    fid, _ = artist_follow.artist_follow("lea", "Zaz", "b", None, 0)
    music.total, music.fail = 41, True
    for _ in range(artist_follow.TRIES):
        assert not stores.ARTFOL.data[fid]["queue"] or stores.ARTFOL.data[fid]["queue"][0]["tries"]
        artist_follow.job_artist_check("lea", fid)
    assert not stores.ARTFOL.data[fid]["queue"]
    assert "introuvable" in stores.FEED.items("lea")[-1]["text"]


# --- Pochettes, propositions -------------------------------------------------------------
def test_une_pochette_introuvable_est_redemandee_le_lendemain(stores, monkeypatch):
    asked, given = [], [None, "https://image"]
    monkeypatch.setattr(playlist_sources, "source_cover", lambda f: asked.append(1) or given[len(asked) - 1])
    monkeypatch.setattr(covers, "cover_one", lambda *a, **k: False)
    monkeypatch.setattr(covers, "_all_playlists", lambda: [])
    f = stores.FOLLOW.data["f"] = {"pid": "p", "user": "lea", "cover": None}      # panne sous la 0.4.1
    covers.covers_pass()
    covers.covers_pass()
    assert len(asked) == 1 and f["cover"] is None
    f["cover_ts"] -= 90000
    covers.covers_pass()
    assert f["cover"] == "https://image"


def test_les_pochettes_des_playlists_supprimees_sont_oubliees(stores, monkeypatch):
    monkeypatch.setattr(user_library, "user_playlists", lambda u: {})
    monkeypatch.setattr(covers, "cover_one", lambda *a, **k: False)
    stores.COVERS.data = {"la": {"tag": "user"}, "partie": "top"}
    monkeypatch.setattr(navidrome, "native", lambda *a, **k: [])
    covers.covers_pass()
    assert len(stores.COVERS.data) == 2              # aucune réponse utile : on ne touche à rien
    monkeypatch.setattr(navidrome, "native", lambda *a, **k: [{"id": "la", "name": "x"}])
    covers.covers_pass()
    assert list(stores.COVERS.data) == ["la"]


def test_une_recherche_en_panne_n_est_pas_retenue(stores, monkeypatch):
    class Search:
        down = True

        def get_search_suggestions(self, q):
            return []

        def search(self, q, **k):
            if self.down:
                raise RuntimeError("panne")
            return [] if k.get("filter") else [{"resultType": "song", "videoId": "v", "title": "Je veux",
                                                "artists": [{"name": "Zaz"}]}]
    yt = Search()
    monkeypatch.setattr(suggestions, "ytm", lambda: yt)
    assert suggestions.suggest("lea", "je veux panne")["items"] == []
    yt.down = False
    assert suggestions.suggest("lea", "je veux panne")["items"][0]["title"] == "Je veux"
