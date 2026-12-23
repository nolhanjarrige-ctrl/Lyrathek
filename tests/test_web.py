import shutil

import pytest
from mutagen import File as MutagenFile

from lyra import config, core, web


@pytest.fixture
def alone(monkeypatch):
    """Ni Navidrome, ni Shazam, ni Internet."""
    monkeypatch.setattr(core, "already_owned", lambda *a, **k: None)
    monkeypatch.setattr(core, "shazam_ok", lambda: False)
    monkeypatch.setattr(core, "find_cover", lambda *a: (None, None))
    web.FEED.data.clear()


def sent(sound, name):
    path = config.TMP_DIR / f"web_x{name[name.rindex('.'):]}"
    shutil.copy(sound(3, name="s" + path.suffix), path)
    return path


@pytest.mark.parametrize("name", ["03 - Zaz - Je veux.mp3", "Zaz - Je veux.flac", "Zaz - Je veux.m4a"])
def test_mes_fichiers_d_apres_le_nom(alone, sound, name):
    web.job_add_file("lea", sent(sound, name), name)
    got = config.MUSIC_DIR / "Zaz" / "Je veux" / f"Zaz - Je veux{name[name.rindex('.'):]}"
    assert got.is_file() and MutagenFile(str(got), easy=True)["artist"] == ["Zaz"]
    assert core._load_added()[-1]["user"] == "lea"
    assert not list(config.TMP_DIR.iterdir())


def test_mes_fichiers_gardent_leurs_tags(alone, sound):
    path = sent(sound, "x.mp3")
    core.write_tags(path, "Vrai titre", "Vrai artiste", "Vrai album")
    web.job_add_file("lea", path, "Autre - Chose.mp3")
    assert (config.MUSIC_DIR / "Vrai artiste/Vrai album/Vrai artiste - Vrai titre.mp3").is_file()


def test_fichier_illisible_ou_inconnu(alone, sound):
    bad = config.TMP_DIR / "web_b.mp3"
    bad.write_text("pas de la musique")
    web.job_add_file("lea", bad, "b.mp3")
    web.job_add_file("lea", sent(sound, "piste.mp3"), "piste.mp3")
    texts = [i["text"] for i in web.FEED.items("lea")]
    assert "lisible" in texts[0] and "Renomme" in texts[1]
    assert not list(config.MUSIC_DIR.iterdir()) and not list(config.TMP_DIR.iterdir())
