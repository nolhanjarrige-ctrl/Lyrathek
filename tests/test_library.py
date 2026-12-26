import pytest

from lyra import config
from lyra.music import history, library


def test_range_dans_artiste_album(sound):
    dest, new = library.add(sound(), "Angèle", "Balance ton quoi", "Brol")
    assert new
    assert library.relative(dest) == "Angèle/Brol/Angèle - Balance ton quoi.mp3"


def test_sans_album_le_titre_sert_d_album(sound):
    dest, _ = library.add(sound(), "NOMAD", "Titan")
    assert library.relative(dest) == "NOMAD/Titan/NOMAD - Titan.mp3"


def test_meme_morceau_deux_fois(sound):
    first, _ = library.add(sound(3, "a.mp3"), "A", "B")
    again = sound(3, "b.mp3")
    dest, new = library.add(again, "A", "B")
    assert (dest, new) == (first, False)
    assert not again.exists()
    assert len(list(config.MUSIC_DIR.rglob("*.mp3"))) == 1


def test_meme_nom_autre_duree_garde_les_deux(sound):
    library.add(sound(3, "a.mp3"), "A", "B")
    dest, new = library.add(sound(9, "b.mp3"), "A", "B")
    assert new and dest.name == "A - B (1).mp3"


@pytest.mark.parametrize("nom", ["..", "../../etc", "/etc/passwd", ".cache", "a\x00b", "", "日本" * 200])
def test_un_nom_hostile_reste_dans_la_bibliotheque(sound, nom):
    dest, _ = library.add(sound(), nom, nom, nom)
    assert dest.resolve().is_relative_to(config.MUSIC_DIR.resolve())
    assert len(dest.relative_to(config.MUSIC_DIR).parts) == 3
    assert not any(p.startswith(".") for p in dest.relative_to(config.MUSIC_DIR).parts)


def test_disque_debranche(sound):
    src = sound()
    config.MUSIC_DIR.rmdir()
    with pytest.raises(RuntimeError, match="dossier de musique introuvable"):
        library.add(src, "A", "B")
    assert src.exists()


def test_echec_de_copie_ne_laisse_rien(sound, monkeypatch):
    src = sound()

    def boom(*_a):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(library.shutil, "copyfile", boom)
    with pytest.raises(OSError):
        library.add(src, "A", "B")
    assert src.exists() and list(config.MUSIC_DIR.iterdir()) == []


def test_corbeille(sound):
    dest, _ = library.add(sound(), "A", "B")
    dest.with_suffix(".lrc").write_text("[00:01.00]la")
    gone = library.trash(dest)
    assert gone.exists() and gone.with_suffix(".lrc").exists()
    assert list(config.MUSIC_DIR.iterdir()) == []         # dossiers vides retirés


def test_retrouve_un_fichier_deplace(sound):
    dest, _ = library.add(sound(), "Mylène Farmer", "Désenchantée")
    rel = library.relative(dest)
    moved = config.MUSIC_DIR / "Mylène Farmer" / "01 Désenchantée.mp3"
    dest.rename(moved)
    assert library.find("Mylène Farmer", "Désenchantée", rel) == moved.resolve()
    assert library.find("Quelqu'un d'autre", "Désenchantée", rel) is None


def test_ne_sort_pas_de_la_bibliotheque(sound):
    out = config.DATA_DIR / "secret.mp3"
    sound().rename(out)
    assert library.find("x", "secret", "../data/secret.mp3") is None


def test_nas_debranche_dossier_vide(sound):
    dest, _ = library.add(sound(3, "a.mp3"), "A", "B")
    away = config.MUSIC_DIR.with_name("ailleurs")
    config.MUSIC_DIR.rename(away)                # le point de montage reste, vide
    config.MUSIC_DIR.mkdir()
    src = sound(3, "b.mp3")
    assert library.missing()
    with pytest.raises(RuntimeError, match="introuvable"):
        library.add(src, "C", "D")
    assert src.exists() and not any(config.MUSIC_DIR.iterdir())
    config.MUSIC_DIR.rmdir()
    away.rename(config.MUSIC_DIR)
    assert library.add(src, "C", "D")[1]


def test_bibliotheque_videe_par_la_corbeille(sound):
    dest, _ = library.add(sound(3, "a.mp3"), "A", "B")
    library.trash(dest)
    assert not library.missing()
    assert library.add(sound(3, "b.mp3"), "A", "B")[1]


def test_demarre_sans_le_disque(sound, monkeypatch):
    monkeypatch.setattr(config.shutil, "which", lambda tool: tool)
    library.add(sound(), "A", "B")
    config.shutil.rmtree(config.MUSIC_DIR)
    assert library.missing() and not config.problems()
    config.MUSIC_SEEN.unlink()
    assert any("n'existe pas" in p for p in config.problems())


def test_retirer_n_enleve_jamais_un_autre_titre(sound):
    """« One » effacé à la main : « One And Only » n'a rien à voir."""
    one, _ = library.add(sound(3, "a.mp3"), "Adele", "One")
    history.record_added("lea", {"artist": "Adele", "title": "One"}, library.relative(one))
    others = [library.add(sound(4 + 2 * i, f"{i}.mp3"), "Adele", t)[0]
              for i, t in enumerate(["One And Only", "99 One", "Remix - One"])]
    one.unlink()
    done, text = history.do_undo(history.load_added()[0]["id"])
    assert not done and "introuvable" in text
    assert all(p.exists() for p in others)


@pytest.mark.parametrize("nom", ["One", "01 One", "7. One", "07 - One", "Adele - One", "03 - Adele - One", "ADELE - one",
                                 "1-03 One"])
def test_retrouve_le_titre_exact(sound, nom):
    path = config.MUSIC_DIR / "Adele" / f"{nom}.mp3"
    path.parent.mkdir()
    sound().rename(path)
    assert library.find("Adele feat. X", "One", "Adele/parti.mp3") == path.resolve()


def test_retrouve_un_titre_en_signes(sound):
    dest, _ = library.add(sound(), "XXX", "???")
    moved = config.MUSIC_DIR / dest.name
    dest.rename(moved)
    assert library.find("XXX", "???", "parti.mp3") == moved.resolve()
