"""Reconnaître un même titre ou un même artiste, sans confondre deux noms voisins."""
import pytest

from lyra import navidrome
from lyra.music import history, identify, owned, sources
from lyra.music.smart_search import norm


@pytest.mark.parametrize("a, b", [
    ("Désenchantée", "DESENCHANTEE"), ("Get Lucky (feat. Pharrell)", "Get Lucky"), ("Titan [Official]", "titan"),
    ("حُب", "حب"), ("C’est la vie", "C'est la vie")])
def test_memes_noms(a, b):
    assert norm(a) == norm(b)


@pytest.mark.parametrize("a, b", [("दिल", "दाल"), ("รัก", "รุก"), ("が", "か"), ("Video", "Clip"), ("!!!", "???")])
def test_noms_differents(a, b):
    assert norm(a) and norm(b) and norm(a) != norm(b)


@pytest.fixture
def library(monkeypatch):
    songs = []
    monkeypatch.setattr(navidrome, "call", lambda *a, **k: {"searchResult3": {"song": songs}})
    return lambda artist, title: songs.append({"id": "1", "artist": artist, "title": title})


@pytest.mark.parametrize("artist, there", [
    ("Adele", True), ("ADELE", True), ("Adele feat. X", True), ("Adele, X", True), ("Adèle", True),
    ("A", False), ("Del", False), ("!!!", False)])
def test_deja_la_seulement_le_meme_artiste(library, artist, there):
    library("Adele", "Hello")
    assert bool(owned.already_owned(artist, "Hello")) is there
    history.record_added("lea", {"artist": "Adele", "title": "Hi"}, "x")      # pas encore relu par Navidrome
    assert bool(owned.already_owned(artist, "Hi")) is there


def test_deja_la_avec_d_autres_artistes(library):
    library("The Beatles & Billy Preston", "Get Back")
    assert owned.already_owned("Beatles", "Get Back")
    library("米津玄師、菅田将暉", "灰色と青")
    assert owned.already_owned("米津玄師", "灰色と青")


def test_ressemblance_sans_la_casse():
    assert identify.similarity("BAD BOY", "Bad Boy") == 100


@pytest.mark.parametrize("text, want", [
    ("Baby: Justin Bieber", (None, "Baby: Justin Bieber")), ("Soundtrack: Interstellar", (None, "Soundtrack: Interstellar")),
    ("titre: Titan artiste: NOMAD", ("NOMAD", "Titan")), ("artiste : NOMAD titre : Titan", ("NOMAD", "Titan")),
    ("NOMAD - Titan", ("NOMAD", "Titan"))])
def test_etiquettes(text, want):
    assert sources.split_artist_title(text) == want
