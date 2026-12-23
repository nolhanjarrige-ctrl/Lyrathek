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


def test_supprimer_un_compte(alone, monkeypatch):
    calls = []

    def native(method, path, *a, **k):
        calls.append((method, path))
        return [{"id": "1", "userName": "admin", "isAdmin": True},
                {"id": "2", "userName": "Lea", "isAdmin": False},
                {"id": "3", "userName": "chef", "isAdmin": True}]
    monkeypatch.setattr(web, "nd_native", native)
    cookie = f"{web.COOKIE}={web.make_cookie('lea')}"
    assert web.read_cookie(cookie) == "lea"
    web.TOKENS.data["lea"] = {"t": "t", "s": "s"}
    web.FOLLOW.data.update(a={"user": "lea"}, b={"user": "tom"})
    web.WORK.lots.append(("lea", web.job_text, ("x",)))
    web.FEED.add("lea", "bonjour")
    web.core._save_added([{"id": "1", "user": "lea", "ts": 1, "path": "a.mp3"}])
    for user in ("admin", "chef"):
        with pytest.raises(ValueError):
            web.delete_account("admin", user)
    assert ("DELETE", "/api/user/3") not in calls
    web.delete_account("admin", "lea")
    assert calls[-1] == ("DELETE", "/api/user/2")
    assert web.read_cookie(cookie) is None           # un ancien appareil est déconnecté
    assert "lea" not in web.TOKENS.data and list(web.FOLLOW.data) == ["b"]
    assert not web.WORK.lots and web.core._load_added()[0]["user"] is None
    web.FEED.add("lea", "fin d'un travail en cours")
    assert "lea" not in web.FEED.data
    web.FOLLOW.data.clear()
    web.GONE.data.clear()
