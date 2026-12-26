"""Réparer les tags depuis l'Admin : rien sans accord, rien de perdu, tout s'annule."""
import time

import pytest

from lyra import config, navidrome
from lyra.jobs import tag_repair
from lyra.music import details, history, library, tags
from test_tags import JPEG

DEEZER = {"data": [{"id": 5, "title": "Titan", "artist": {"name": "NOMAD"}, "album": {"id": 8, "title": "Titan"}}]}
TRACK = {"release_date": "2020-02-03", "track_position": 1, "disk_number": 1, "isrc": "X1", "contributors": []}


@pytest.fixture
def repair(stores, monkeypatch):
    def deezer(url):
        assert "itunes" not in url
        return TRACK if "/track/" in url else {"genres": {"data": [{"name": "Rap"}]}} if "/album/" in url else DEEZER
    monkeypatch.setattr(details, "_get", deezer)
    monkeypatch.setattr(tag_repair, "GAP", 0)
    monkeypatch.setattr(tags, "find_cover", lambda path, meta: (JPEG, "essai"))
    monkeypatch.setattr(navidrome, "start_scan", lambda: None)
    return stores.REPAIR


def wait(repair):
    for _ in range(300):
        if repair.data["state"] == "ready":
            return tag_repair.view()
        time.sleep(0.05)
    raise AssertionError("trop long")


def put(sound, name, seconds=3, **values):
    path = config.MUSIC_DIR / name
    path.parent.mkdir(parents=True, exist_ok=True)
    sound(seconds, "s" + path.suffix).rename(path)
    if values:
        tags.write_tags(path, **values)
    return path


@pytest.mark.parametrize("ext", ["mp3", "m4a", "flac", "opus"])
def test_analyser_reparer_annuler(repair, sound, ext):
    path = put(sound, f"NOMAD/x/piste.{ext}", title="NOMAD - Titan (Official Video)", artist="NOMAD",
               album="NOMAD - Titan (Official Video)", genre="Chanson")
    before, first = path.read_bytes(), tags.read(path)
    song = library.sound_print(path)
    tag_repair.scan()
    seen = wait(repair)
    assert path.read_bytes() == before                      # l'analyse ne touche à rien
    [it] = seen["items"]
    assert it["old"]["title"] == ["NOMAD - Titan (Official Video)"] and it["new"]["title"] == ["Titan"]
    assert it["new"]["album"] == ["Titan"] and it["new"]["date"] == ["2020-02-03"] and it["cover"]
    assert "genre" not in it["new"] and "names" not in it   # ce qui est rempli reste
    tag_repair.apply(set(), True)
    seen = wait(repair)
    got = tags.read(path)
    assert (seen["repaired"], seen["todo"], seen["failed"]) == (1, 0, [])
    assert (got["title"], got["genre"], got["albumartist"]) == (["Titan"], ["Chanson"], ["NOMAD"]) and tags.has_cover(path)
    assert library.sound_print(path) == song and [p.name for p in path.parent.iterdir()] == [path.name]
    tag_repair.undo()
    seen = wait(repair)
    assert tags.read(path) == first and not tags.has_cover(path) and (seen["repaired"], seen["todo"]) == (0, 1)


def test_seulement_ce_qui_est_coche(repair, sound):
    a = put(sound, "a.mp3", 3, title="A (Lyrics)", artist="Z")
    b = put(sound, "b.mp3", 5, title="B (Lyrics)", artist="Z")
    tag_repair.scan()
    ids = {i["title"]: i["id"] for i in wait(repair)["items"]}
    with pytest.raises(ValueError, match="coché"):
        tag_repair.apply(set(), False)
    tag_repair.apply({ids["B (Lyrics)"]}, False)
    wait(repair)
    assert tags.read(a)["title"] == ["A (Lyrics)"] and tags.read(b)["title"] == ["B"]
    tag_repair.apply(set(), True)
    assert wait(repair)["repaired"] == 2 and tags.read(a)["title"] == ["A"]
    tag_repair.scan()                                       # une nouvelle analyse n'empêche pas d'annuler
    assert wait(repair)["repaired"] == 2
    tag_repair.undo()
    wait(repair)
    assert tags.read(a)["title"] == ["A (Lyrics)"] and tags.read(b)["title"] == ["B (Lyrics)"]


def test_une_coupure_juste_apres_l_ecriture(repair, sound):
    a = put(sound, "a.mp3", title="A (Lyrics)", artist="Z")
    tag_repair.scan()
    wait(repair)
    [it] = repair.data["items"]
    tags.write_tags(a, **it["new"])                         # fait, mais pas noté
    tag_repair.apply(set(), True)
    assert wait(repair)["repaired"] == 1
    tag_repair.undo()
    wait(repair)
    assert tags.read(a)["title"] == ["A (Lyrics)"]


def test_un_fichier_change_entre_temps_est_laisse(repair, sound):
    a, b = put(sound, "a.mp3", title="A (Lyrics)", artist="Z"), put(sound, "b.mp3", 5, title="B (Lyrics)", artist="Z")
    tag_repair.scan()
    wait(repair)
    tags.write_tags(a, title="Corrigé à la main")
    b.unlink()
    tag_repair.apply(set(), True)
    seen = wait(repair)
    assert seen["repaired"] == 0 and {f["why"] for f in seen["failed"]} == {
        "tags changés depuis l'analyse", "fichier déplacé depuis l'analyse"}
    assert tags.read(a)["title"] == ["Corrigé à la main"]


def test_ce_qui_est_complet_ou_inconnu_n_est_pas_propose(repair, sound):
    whole = put(sound, "a.mp3", title="Titan", artist="NOMAD", album="Titan", albumartist="NOMAD", date="2020", genre="Rap",
                tracknumber="1", discnumber="1", isrc="X1")
    tags.embed_cover(whole, JPEG)
    put(sound, "piste.mp3")                                 # ni titre ni artiste : on ne devine pas
    (config.MUSIC_DIR / "casse.mp3").write_text("rien")
    tag_repair.scan()
    seen = wait(repair)
    assert seen["items"] == [] and (seen["done"], seen["total"]) == (3, 3)


def test_plusieurs_artistes_et_compilations(repair, sound):
    path = put(sound, "a.flac", title="Titan", artist=["NOMAD", "Zed"], album="Ete", compilation="1")
    got = tag_repair.propose(path)
    assert got["new"]["artists"] == ["NOMAD", "Zed"] and not {"artist", "albumartist"} & set(got["new"])


def test_un_son_change_n_est_jamais_ecrit(sound):
    path = put(sound, "a.mp3", title="A")
    before = path.read_bytes()
    with pytest.raises(RuntimeError, match="son a changé"):
        library.rewrite(path, lambda tmp: tmp.write_bytes(sound(9, "z.mp3").read_bytes()))
    assert path.read_bytes() == before and len(list(config.MUSIC_DIR.iterdir())) == 1


def test_on_retire_encore_un_morceau_repare(repair, sound):
    path = put(sound, "NOMAD/T/x.mp3", title="Titan (Lyrics)", artist="NOMAD")
    history.record_added("lea", {"artist": "NOMAD", "title": "Titan (Lyrics)"}, library.relative(path), library.sound_print(path))
    tag_repair.scan()
    wait(repair)
    tag_repair.apply(set(), True)
    wait(repair)
    assert history.do_undo(history.load_added()[0]["id"])[0] and not path.exists()


def test_un_seul_travail_et_un_redemarrage(repair, sound, monkeypatch):
    put(sound, "a.mp3")
    repair.data = {"state": "scan", "items": []}
    with pytest.raises(ValueError, match="déjà en cours"):
        tag_repair.scan()
    tag_repair.resume()
    assert (tag_repair.view()["state"], tag_repair.view()["stopped"]) == ("ready", True)
