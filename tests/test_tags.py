"""Des tags complets et justes, et des morceaux qu'on retrouve même renommés."""
import io
import subprocess

import pytest
from mutagen import File as MutagenFile
from mutagen.id3 import ID3
from PIL import Image

from lyra import config
from lyra.music import details, history, library, tags, title_tidy

ITUNES = {"results": [
    {"artistName": "Angèle", "trackName": "Balance ton quoi (Live)", "collectionName": "Live", "trackNumber": 9},
    {"artistName": "Karaoké Pro", "trackName": "Balance ton quoi", "collectionName": "Hits", "trackNumber": 4},
    {"artistName": "Angèle", "trackName": "Balance ton quoi", "collectionName": "Tubes 2019", "trackNumber": 7,
     "collectionArtistName": "Various Artists", "releaseDate": "2018-01-01T00:00:00Z"},
    {"artistName": "Angèle", "trackName": "Balance ton quoi", "collectionName": "Brol La Suite", "trackNumber": 11,
     "discNumber": 1, "releaseDate": "2019-11-08T07:00:00Z", "primaryGenreName": "Pop"},
    {"artistName": "Angèle", "trackName": "Balance ton quoi", "collectionName": "Brol", "trackNumber": 6,
     "discNumber": 1, "releaseDate": "2018-10-05T07:00:00Z", "primaryGenreName": "Pop"}]}
DEEZER = {"data": [{"id": 5, "title": "Balance ton quoi", "artist": {"name": "Angèle"}, "album": {"id": 8, "title": "Brol"}}]}
ALBUM = {"genres": {"data": [{"name": "Chanson"}]}}
TRACK = {"release_date": "2018-10-05", "track_position": 6, "disk_number": 1, "isrc": "BEA991800011",
         "contributors": [{"name": "Angèle"}]}


@pytest.fixture
def web(monkeypatch):
    def answer(itunes=None, deezer=None, track=None):
        monkeypatch.setattr(details, "_get", lambda url: (
            itunes if "itunes" in url else track if "/track/" in url else ALBUM if "/album/" in url else deezer) or {})
        monkeypatch.setattr(tags, "find_cover", lambda *a: (JPEG, "essai"))
    return answer


def jpeg():
    out = io.BytesIO()
    Image.new("RGB", (600, 600), "red").save(out, "JPEG")
    return out.getvalue()


JPEG = jpeg()
FORMATS = ["x.mp3", "x.m4a", "x.flac", "x.ogg", "x.opus"]


@pytest.mark.parametrize("name", FORMATS)
def test_tout_est_ecrit_dans_chaque_format(sound, web, name):
    if name == "x.ogg":                          # Ogg Vorbis : « .ogg » donne parfois de l'Opus ou du FLAC
        src = sound(3, "source.wav")
        path = src.with_name(name)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-ac", "2", "-c:a", "vorbis", "-strict", "-2",
                        str(path)], check=True)
    else:
        path = sound(3, name)
    web(ITUNES, DEEZER, TRACK)
    before = library.sound_print(path)
    meta = {"title": "Angèle - Balance ton quoi (Clip Officiel)", "artist": "Angèle", "album": "Brol"}
    tags.finalize(path, meta, "lea")
    got = MutagenFile(str(path), easy=True)
    assert {k: got[k] for k in ("title", "artist", "artists", "albumartist", "album", "date", "genre", "isrc")} == {
        "title": ["Balance ton quoi"], "artist": ["Angèle"], "artists": ["Angèle"], "albumartist": ["Angèle"],
        "album": ["Brol"], "date": ["2018-10-05"], "genre": ["Pop"], "isrc": ["BEA991800011"]}
    assert got["tracknumber"][0].split("/")[0] == "6" and tags.has_cover(path)
    assert (meta["title"], meta["albumartist"]) == ("Balance ton quoi", "Angèle")
    assert before and library.sound_print(path) == before       # le son, lui, n'a pas bougé


def test_jamais_la_fiche_d_une_autre_version(web):
    web(ITUNES, DEEZER, TRACK)
    for title in ("Balance ton quoi (slowed)", "Balance ton quoi (Remix)", "Balance"):
        assert details.look({"artist": "Angèle", "title": title, "album": None}) == {
            "albumartist": "Angèle", "artists": ["Angèle"]}


def test_le_numero_suit_son_album(web):
    web(ITUNES)
    meta = {"artist": "Angèle", "title": "Balance ton quoi"}
    assert details.look({**meta, "album": "Brol La Suite"})["tracknumber"] == "11"
    assert "tracknumber" not in details.look({**meta, "album": "Un autre"})
    got = details.look({**meta, "album": None})
    assert (got["album"], got["tracknumber"], got["date"]) == ("Brol La Suite", "11", "2018-10-05")


@pytest.mark.parametrize("artist, whole, want", [
    ("Angèle, Damso", [], ["Angèle", "Damso"]), ("A feat. B", [], ["A", "B"]), ("Simon & Garfunkel", [], ["Simon & Garfunkel"]),
    ("Tyler, The Creator", [], ["Tyler, The Creator"]), ("Bon, Entendeur", ["Bon, Entendeur"], ["Bon, Entendeur"]),
    ("", [], [])])
def test_plusieurs_artistes(artist, whole, want):
    assert details.split_artists(artist, whole) == want


def test_itunes_ecrit_les_artistes_d_un_seul_tenant(web):
    web({"results": [{"artistName": "Daft Punk, Pharrell Williams & Nile Rodgers", "trackName": "Get Lucky",
                      "collectionName": "Random Access Memories (Deluxe)"}, {"artistName": "Daft Punk",
                      "trackName": "Get Lucky", "collectionName": "Random Access Memories", "trackNumber": 8}]})
    got = details.look({"artist": "Daft Punk, Pharrell Williams, Nile Rodgers", "title": "Get Lucky"})
    assert got["artists"] == ["Daft Punk", "Pharrell Williams", "Nile Rodgers"] and got["albumartist"] == "Daft Punk"
    assert (got["album"], got["tracknumber"]) == ("Random Access Memories", "8")


def test_garde_l_ecriture_des_noms(web):
    web(None, {"data": [{"id": 5, "title": "TITAN", "artist": {"name": "Nomad"}, "album": {"id": 1, "title": "TITAN"}}]},
        {**TRACK, "contributors": [{"name": "Nomad"}]})
    got = details.look({"artist": "NOMAD", "title": "Titan"})
    assert (got["artists"], got["albumartist"], got["album"]) == (["NOMAD"], "NOMAD", "Titan")


def test_un_invite_de_plus(web):
    web(None, DEEZER, {**TRACK, "contributors": [{"name": "Damso"}, {"name": "Angèle"}]})
    got = details.look({"artist": "Angèle", "title": "Balance ton quoi", "album": "Brol"})
    assert got["artists"] == ["Angèle", "Damso"] and got["albumartist"] == "Angèle" and got["genre"] == "Chanson"


@pytest.mark.parametrize("title, artist, want", [
    ("Titan (Official Music Video)", "NOMAD", "Titan"), ("NOMAD - Titan [4K] (Lyrics)", "NOMAD", "Titan"),
    ("Titan | Clip officiel", "NOMAD", "Titan"), ("Titan Official Audio", "NOMAD", "Titan"),
    ("Titan (Official Video HD)", "NOMAD", "Titan"), ("Damso - Titan", "NOMAD, Damso", "Titan"),
    # Ce qui fait partie du nom, ou dit la version, reste
    ("Titan (Official Remix)", "NOMAD", "Titan (Official Remix)"), ("Titan (feat. Zed)", "NOMAD", "Titan (feat. Zed)"),
    ("Titan (slowed + reverb)", "NOMAD", "Titan (slowed + reverb)"), ("Titan - Live", "NOMAD", "Titan - Live"),
    ("Video Killed the Radio Star", "The Buggles", "Video Killed the Radio Star"), ("Video", "India.Arie", "Video"),
    ("(Official Video)", "NOMAD", "(Official Video)"), ("Titan (Taylor's Version)", "T", "Titan (Taylor's Version)"),
    ("???", "XXX", "???"), ("Clip", "NOMAD", "Clip"), ("Titan (Full Version)", "N", "Titan (Full Version)")])
def test_un_titre_propre(title, artist, want):
    assert title_tidy.clean_title(title, artist) == want


def test_des_tags_abimes_sont_refaits(sound, monkeypatch):
    path = sound()
    real, calls = tags.MutagenFile, []

    def flaky(name, easy=False):
        calls.append(easy)
        return {} if len(calls) == 2 else real(name, easy=easy)      # la première relecture ne voit rien
    monkeypatch.setattr(tags, "MutagenFile", flaky)
    tags.write_tags(path, "T", "A", "B")
    assert real(str(path), easy=True)["title"] == ["T"]
    monkeypatch.setattr(tags, "MutagenFile", lambda name, easy=False: None)
    with pytest.raises(RuntimeError, match="illisible"):
        tags.write_tags(path, "T")


def test_un_fichier_envoye_garde_ses_tags(sound, web):
    web(ITUNES, DEEZER, TRACK)
    path = sound(3, "x.flac")
    tags.write_tags(path, "Balance ton quoi", ["Angèle", "Une amie"], "Brol", date="1999", genre="Chanson")
    tags.complete(path, {"title": "Balance ton quoi", "artist": "Angèle", "album": "Brol"})
    got = MutagenFile(str(path), easy=True)
    assert (got["date"], got["genre"], got["tracknumber"]) == (["1999"], ["Chanson"], ["6"])
    assert got["artist"] == got["artists"] == ["Angèle", "Une amie"] and tags.has_cover(path)


def added(sound, name="a.mp3", seconds=3, **meta):
    meta = {"artist": "NOMAD", "title": "Titan (Official Video)", **meta}
    src = sound(seconds, name)
    tags.write_tags(src, meta["title"], meta["artist"])
    dest, _ = library.add(src, meta["artist"], meta["title"])
    history.record_added("lea", meta, library.relative(dest), library.sound_print(dest))
    return dest, history.load_added()[-1]["id"]


def test_retire_un_morceau_renomme_et_retague(sound):
    dest, rid = added(sound)
    added(sound, "b.mp3", 3.4, title="Autre")
    clean = config.MUSIC_DIR / "Nomad Official" / "07 Un nom tout propre.mp3"
    clean.parent.mkdir()
    dest.rename(clean)
    ID3(clean).delete(clean)
    tags.write_tags(clean, "Un nom tout propre", "Nomad Official")
    tags.embed_cover(clean, JPEG)
    done, text = history.do_undo(rid)
    assert done, text
    assert not clean.exists() and len(list(config.MUSIC_DIR.rglob("*.mp3"))) == 1


def test_un_autre_son_a_pris_sa_place(sound):
    dest, rid = added(sound)
    moved = config.MUSIC_DIR / "ailleurs.mp3"
    dest.rename(moved)
    sound(9, "z.mp3").rename(dest)
    assert history.do_undo(rid)[0] and dest.exists() and not moved.exists()


def test_un_ancien_ajout_se_retrouve_par_ses_tags(sound):
    dest, _ = added(sound, title="Titan")
    moved = config.MUSIC_DIR / "piste.mp3"
    dest.rename(moved)
    assert library.find("NOMAD", "Titan", "parti.mp3") == moved.resolve()
    assert library.find("NOMAD", "Tita", "parti.mp3") is None and library.find("Zed", "Titan", "parti.mp3") is None


def test_les_anciens_ajouts_recoivent_leur_empreinte(sound):
    dest, rid = added(sound)
    print_ = history.load_added()[0]["sound"]
    lst = history.load_added()
    del lst[0]["sound"]
    history.save_added([*lst, {"id": "p", "ts": 1, "path": "parti.mp3", "undone": False}])
    data = dest.read_bytes()
    assert history.learn_sounds() == 1 and history.learn_sounds() == 0
    assert history.load_added()[0]["sound"] == print_ and dest.read_bytes() == data


def test_range_chez_l_artiste_de_l_album(sound):
    dest, _ = library.add(sound(), "Angèle, Damso", "Démons", "Nonante-Cinq", "Angèle")
    assert library.relative(dest) == "Angèle/Nonante-Cinq/Angèle, Damso - Démons.mp3"
    assert library.find("Damso", "Démons", "parti.mp3") == dest.resolve()
