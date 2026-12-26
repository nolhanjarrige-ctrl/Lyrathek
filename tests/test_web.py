import shutil

import pytest
from mutagen import File as MutagenFile

from lyra import config, navidrome
from lyra.jobs import requests, store, work
from lyra.music import history, owned, shazam_id, tags
from lyra.server import accounts, auth


@pytest.fixture
def alone(monkeypatch):
    """Ni Navidrome, ni Shazam, ni Internet."""
    monkeypatch.setattr(owned, "already_owned", lambda *a, **k: None)
    monkeypatch.setattr(shazam_id, "available", lambda: False)
    monkeypatch.setattr(tags, "find_cover", lambda *a: (None, None))
    store.FEED.data.clear()


def sent(sound, name):
    path = config.TMP_DIR / f"web_x{name[name.rindex('.'):]}"
    shutil.copy(sound(3, name="s" + path.suffix), path)
    return path


@pytest.mark.parametrize("name", ["03 - Zaz - Je veux.mp3", "Zaz - Je veux.flac", "Zaz - Je veux.m4a"])
def test_mes_fichiers_d_apres_le_nom(alone, sound, name):
    requests.job_add_file("lea", sent(sound, name), name)
    got = config.MUSIC_DIR / "Zaz" / "Je veux" / f"Zaz - Je veux{name[name.rindex('.'):]}"
    assert got.is_file() and MutagenFile(str(got), easy=True)["artist"] == ["Zaz"]
    assert history.load_added()[-1]["user"] == "lea"
    assert not list(config.TMP_DIR.iterdir())


def test_mes_fichiers_gardent_leurs_tags(alone, sound):
    path = sent(sound, "x.mp3")
    tags.write_tags(path, "Vrai titre", "Vrai artiste", "Vrai album")
    requests.job_add_file("lea", path, "Autre - Chose.mp3")
    assert (config.MUSIC_DIR / "Vrai artiste/Vrai album/Vrai artiste - Vrai titre.mp3").is_file()


def test_mes_fichiers_gardent_tous_leurs_artistes(alone, sound):
    path = sent(sound, "x.flac")
    audio = MutagenFile(str(path))
    audio["artist"], audio["title"] = ["Daft Punk", "Pharrell Williams"], "Get Lucky"
    audio.save()
    requests.job_add_file("lea", path, "x.flac")
    got = MutagenFile(str(config.MUSIC_DIR / "Daft Punk/Get Lucky/Daft Punk - Get Lucky.flac"))
    assert got["artist"] == ["Daft Punk", "Pharrell Williams"] and got["album"] == ["Get Lucky"]


def test_fichier_illisible_ou_inconnu(alone, sound):
    bad = config.TMP_DIR / "web_b.mp3"
    bad.write_text("pas de la musique")
    requests.job_add_file("lea", bad, "b.mp3")
    requests.job_add_file("lea", sent(sound, "piste.mp3"), "piste.mp3")
    texts = [i["text"] for i in store.FEED.items("lea")]
    assert "lisible" in texts[0] and "Renomme" in texts[1]
    assert not list(config.MUSIC_DIR.iterdir()) and not list(config.TMP_DIR.iterdir())


def test_supprimer_un_compte(alone, monkeypatch):
    calls = []

    def native(method, path, *a, **k):
        calls.append((method, path))
        return [{"id": "1", "userName": "admin", "isAdmin": True},
                {"id": "2", "userName": "Lea", "isAdmin": False},
                {"id": "3", "userName": "chef", "isAdmin": True}]
    monkeypatch.setattr(navidrome, "native", native)
    cookie = f"{auth.COOKIE}={auth.make_cookie('lea')}"
    assert auth.read_cookie(cookie) == "lea"
    store.TOKENS.data["lea"] = {"t": "t", "s": "s"}
    store.FOLLOW.data.update(a={"user": "lea"}, b={"user": "tom"})
    work.WORK.lots.append(("lea", requests.job_text, ("x",)))
    store.FEED.add("lea", "bonjour")
    history.save_added([{"id": "1", "user": "lea", "ts": 1, "path": "a.mp3"}])
    for user in ("admin", "chef"):
        with pytest.raises(ValueError):
            accounts.delete_account("admin", user)
    assert ("DELETE", "/api/user/3") not in calls
    accounts.delete_account("admin", "lea")
    assert calls[-1] == ("DELETE", "/api/user/2")
    assert auth.read_cookie(cookie) is None           # un ancien appareil est déconnecté
    assert "lea" not in store.TOKENS.data and list(store.FOLLOW.data) == ["b"]
    assert not work.WORK.lots and history.load_added()[0]["user"] is None
    store.FEED.add("lea", "fin d'un travail en cours")
    assert "lea" not in store.FEED.data
    store.FOLLOW.data.clear()
    store.GONE.data.clear()
