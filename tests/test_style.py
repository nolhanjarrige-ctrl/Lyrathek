"""Deviner le style d'un son : installé sur demande, jamais bloquant, et les bons mots dans la recherche."""
import base64
import hashlib
import json
import time

import pytest

from lyra import config
from lyra.jobs import nightly
from lyra.music import same_sound, style, style_ear, versions


@pytest.fixture
def installed(stores, tmp_path, monkeypatch):
    monkeypatch.setattr(style, "FOLDER", tmp_path / "style")
    monkeypatch.setattr(style, "READY", tmp_path / "style/ready.json")
    monkeypatch.setattr(style, "free_memory", lambda: 10**10)
    style.FOLDER.mkdir()
    style.READY.write_text(json.dumps(style._version()))
    return style


def hears(monkeypatch, **heard):
    monkeypatch.setattr(style, "_listen", lambda path: heard)


def finished():
    for _ in range(200):
        if not style.view()["step"]:
            return style.view()
        time.sleep(0.02)
    raise AssertionError("trop long")


def test_les_mots_des_styles_probables(installed, monkeypatch):
    hears(monkeypatch, **{"Phonk": 0.55, "Funk brésilien": 0.3, "Techno": 0.1})
    assert style.words("x") == ["phonk", "funk"]
    hears(monkeypatch, Rock=0.9, Phonk=0.05)                # un style qui n'aide pas à trouver un remix
    assert style.words("x") == []


def test_rien_ne_bloque(installed, monkeypatch):
    def broken(path):
        raise RuntimeError("panne")
    monkeypatch.setattr(style, "_listen", broken)
    assert style.words("x") == []
    hears(monkeypatch, Phonk=0.9)
    monkeypatch.setattr(style, "free_memory", lambda: 100 * 1024**2)
    assert style.words("x") == []                           # pas assez de mémoire
    monkeypatch.setattr(style, "free_memory", lambda: None)
    assert style.words("x") == ["phonk"]
    style.turn_off()
    assert style.words("x") == [] and not style.FOLDER.exists()


def test_la_recherche_commence_par_le_style(installed, monkeypatch):
    hears(monkeypatch, Phonk=0.6)
    assert versions.with_style(["Zed Midi", "Zed Midi remix"], "x") == ["Zed Midi", "Zed Midi phonk", "Zed Midi remix"]
    monkeypatch.setattr(style, "words", lambda path: pytest.fail("écoute inutile"))
    assert versions.with_style(["midi slowed", "midi"], "x") == ["midi slowed", "midi"]     # déjà dit
    assert versions.with_style([], "x") == []


def test_find_essaie_le_style(installed, monkeypatch):
    class Clip:
        ways = [1]

        def __init__(self, path):
            pass
    asked = []
    hears(monkeypatch, Phonk=0.6)
    monkeypatch.setattr(same_sound, "available", lambda: True)
    monkeypatch.setattr(same_sound, "Clip", Clip)
    monkeypatch.setattr(versions, "_candidates", lambda q: asked.append(q) or [])
    versions.find("x", ["midi", "midi remix"])
    assert asked == ["midi", "midi phonk", "midi remix"]


def install(monkeypatch, tmp_path, data=b"modele", ok=True):
    source = tmp_path / "source.onnx"
    source.write_bytes(data)
    monkeypatch.setattr(style, "MODEL", {"url": source.as_uri(), "size": len(data),
                                         "sha256": hashlib.sha256(b"modele").hexdigest()})
    monkeypatch.setattr(style, "_runtime", lambda: (style.FOLDER / "lib").mkdir())
    hears(monkeypatch, **({"Rock": 1.0} if ok else {}))
    style.READY.unlink(missing_ok=True)
    style.install()
    return finished()


def test_installer(installed, tmp_path, monkeypatch):
    got = install(monkeypatch, tmp_path)
    assert got["on"] and not got["error"] and {p.name for p in style.FOLDER.iterdir()} == {"lib", "model.onnx", "ready.json"}


@pytest.mark.parametrize("bad", [{"data": b"modifie"}, {"ok": False}])
def test_une_installation_ratee_ne_laisse_rien(installed, tmp_path, monkeypatch, bad):
    got = install(monkeypatch, tmp_path, **bad)
    assert got["error"] and not got["on"] and not style.FOLDER.exists()
    assert install(monkeypatch, tmp_path)["on"]             # et on peut recommencer


def test_apres_un_changement_de_python(installed, monkeypatch):
    monkeypatch.setattr(style, "install", lambda: calls.append(1))
    calls = []
    style.refresh()
    assert not calls
    style.READY.write_text(json.dumps({**style._version(), "python": [3, 1]}))
    assert not style.on()
    style.refresh()
    assert calls == [1] and nightly.style is style


def test_une_mise_a_jour_ratee_est_reessayee(installed, tmp_path, monkeypatch):
    monkeypatch.setattr(style, "MODEL", {"url": (tmp_path / "absent").as_uri(), "size": 1, "sha256": "x"})
    monkeypatch.setattr(style, "_runtime", lambda: None)
    for _ in range(2):
        style.refresh()
        assert finished()["error"] and not style.on() and style.READY.exists()


def test_plus_de_place(installed, monkeypatch):
    monkeypatch.setattr(style, "DISK", 10**18)
    with pytest.raises(ValueError, match="libres"):
        style.install()
    assert not style.view()["step"]


def test_la_vraie_ecoute_est_un_programme_a_part(installed, monkeypatch):
    with pytest.raises(RuntimeError):                       # ni modèle ni moteur ici
        style._listen(config.MUSIC_DIR / "rien.mp3")


def test_le_classement_livre():
    d = json.loads(style_ear.STYLES.read_text(encoding="utf-8"))
    assert len(base64.b64decode(d["weights"])) == 4 * 513 * len(d["styles"])
    assert {"phonk", "funk"} <= set(d["styles"].values())
    # chaque mot de recherche est reconnu comme un style : on ne l'ajoute pas deux fois
    assert all(versions.STYLE.search(w) for w in d["styles"].values() if w)
