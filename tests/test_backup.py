import json
import sqlite3
import zipfile
from pathlib import Path

import pytest

from lyra import backup, config


def fill():
    d = config.DATA_DIR
    (d / "prefs.json").write_text('{"lea": {"mode": "simple"}}')
    (d / "queue.json").write_text("[1]")
    (d / "setup-code").write_text("code")
    (d / "pending").mkdir()
    (d / "pending" / "a.mp3").write_bytes(b"son")
    (d / "trash").mkdir()
    (d / "trash" / "gros.mp3").write_bytes(b"x")
    c = sqlite3.connect(d / "lyra.db")
    c.executescript("create table t(x); insert into t values (1);")
    c.commit()
    c.close()


def test_aller_retour():
    fill()
    made = backup.create()
    assert made.stat().st_mode & 0o777 == 0o600
    assert set(zipfile.ZipFile(made).namelist()) == {backup.INFO, "prefs.json", "pending/a.mp3",
                                                     "lyra.db"}
    (config.DATA_DIR / "prefs.json").write_text("{}")
    (config.DATA_DIR / "track.json").write_text("{}")    # n'existait pas alors
    (config.DATA_DIR / "lyra.db").unlink()
    backup.restore(made)
    assert (config.DATA_DIR / "prefs.json").read_text() == "{}"    # rien avant le redémarrage
    assert backup.apply_waiting() and not backup.WAITING.exists()
    assert json.loads((config.DATA_DIR / "prefs.json").read_text())["lea"]["mode"] == "simple"
    assert not (config.DATA_DIR / "track.json").exists()
    assert (config.DATA_DIR / "trash" / "gros.mp3").exists()
    c = sqlite3.connect(config.DATA_DIR / "lyra.db")
    assert c.execute("select x from t").fetchall() == [(1,)]
    c.close()
    before = zipfile.ZipFile(backup.FOLDER / backup.listing()[0]["name"])
    assert "track.json" in before.namelist()     # les données remplacées restent récupérables
    assert not list(config.TMP_DIR.iterdir())
    assert not backup.apply_waiting()


@pytest.mark.parametrize("name", ["../evade.json", "/etc/x", "backups/a.zip", "trash/a", "queue.json"])
def test_fichier_piege(name, tmp_path):
    p = tmp_path / "x.zip"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr(backup.INFO, "{}")
        z.writestr(name, "{}")
    with pytest.raises(backup.Bad):
        backup.restore(p)
    assert not backup.WAITING.exists()


def test_fichier_abime(tmp_path):
    fill()
    p = tmp_path / "x.zip"
    data = bytearray(backup.create().read_bytes())
    for bad in (b"bonjour", bytes(data[:len(data) // 2])):
        p.write_bytes(bad)
        with pytest.raises(backup.Bad):
            backup.restore(p)


def test_les_dix_dernieres():
    for _ in range(12):
        backup.create()
    assert len(backup.listing()) == backup.KEEP


def test_celle_d_avant_la_mise_a_jour_reste():
    backup.create()
    kept = backup.create(backup.FOLDER / "avant-9.9-abcd.zip")
    for _ in range(12):
        backup.create()
    assert kept.exists()
    names = [b["name"] for b in backup.listing()]
    assert kept.name in names and len(names) == backup.KEEP + 1


def content():
    """Tout ce que contient le dossier de données, sauf les sauvegardes."""
    return {p.relative_to(config.DATA_DIR).as_posix(): p.read_bytes()
            for p in config.DATA_DIR.rglob("*")
            if p.is_file() and p.relative_to(config.DATA_DIR).parts[0] != "backups"}


def changed():
    """Une sauvegarde en attente, et des données qui ont changé depuis."""
    fill()
    backup.restore(backup.create())
    (config.DATA_DIR / "prefs.json").write_text('{"lea": {"mode": "full"}}')
    (config.DATA_DIR / "track.json").write_text("{}")
    waiting = backup.WAITING.read_bytes()
    backup.WAITING.unlink()
    before = content()
    backup.WAITING.write_bytes(waiting)
    return before


def test_disque_plein_pendant_la_restauration(monkeypatch):
    before = changed()
    waiting = backup.WAITING.read_bytes()
    replace = Path.replace
    total = 0
    while True:                                  # l'échec au 1er changement de nom, au 2e…
        left = [total]

        def fail(self, target):
            if self.name != "restore.zip" and backup.FOLDER not in self.parents:
                if left[0] == 0:
                    left[0] = -1
                    raise OSError(28, "No space left on device")
                left[0] -= 1
            return replace(self, target)

        backup.WAITING.write_bytes(waiting)
        monkeypatch.setattr(Path, "replace", fail)
        done = backup.apply_waiting()
        monkeypatch.undo()
        if done:
            break
        assert content() == before
        total += 1
    assert total > 6                             # tous les fichiers y sont passés
    assert json.loads((config.DATA_DIR / "prefs.json").read_text())["lea"]["mode"] == "simple"


def test_disque_plein_avant_la_restauration(monkeypatch):
    before = changed()

    def full(self, path):
        (path / "prefs.json").write_text("{")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(zipfile.ZipFile, "extractall", full)
    assert not backup.apply_waiting()
    assert content() == before


def test_coupure_pendant_la_restauration(monkeypatch):
    """Un arrêt brutal à n'importe quel moment : le démarrage suivant finit le travail."""
    changed()
    waiting = backup.WAITING.read_bytes()
    replace = Path.replace

    class Cut(BaseException):
        pass

    for n in range(7):
        left = [n]

        def cut(self, target):
            if self.name != "restore.zip" and backup.FOLDER not in self.parents:
                if left[0] <= 0:
                    raise Cut
                left[0] -= 1
            return replace(self, target)

        (config.DATA_DIR / "track.json").write_text("{}")
        (config.DATA_DIR / "prefs.json").write_text("{}")
        backup.WAITING.write_bytes(waiting)
        monkeypatch.setattr(Path, "replace", cut)
        with pytest.raises(Cut):
            backup.apply_waiting()
        monkeypatch.undo()
        assert backup.apply_waiting()
        assert set(content()) == {"prefs.json", "lyra.db", "pending/a.mp3", "setup-code",
                                  "trash/gros.mp3"}
        assert "simple" in (config.DATA_DIR / "prefs.json").read_text()


def test_compte_supprime_depuis():
    """Restaurer ne rend ni sa connexion, ni son jeton, ni sa clé à un compte supprimé depuis."""
    d = config.DATA_DIR

    def put(name, data):
        (d / name).write_text(json.dumps(data))

    put("tokens.json", {"lea": {"t": "1"}, "max": {"t": "2"}, "zoe": {"t": "3"}})
    put("keys.json", {"lea": "lyra_1", "max": "lyra_2", "lyra_3": "lea"})
    put("followed.json", {"a": {"user": "lea"}, "b": {"user": "max"}})
    put("gone.json", {"zoe": {"ts": 50, "back": True}})
    made = backup.create()
    put("gone.json", {"zoe": {"ts": 50, "back": True}, "lea": {"ts": 100, "back": False}})
    put("tokens.json", {"max": {"t": "2"}, "zoe": {"t": "3"}})
    backup.restore(made)
    assert backup.apply_waiting()

    def get(name):
        return json.loads((d / name).read_text())

    assert get("gone.json") == {"zoe": {"ts": 50, "back": True}, "lea": {"ts": 100, "back": False}}
    assert set(get("tokens.json")) == {"max", "zoe"}
    assert get("keys.json") == {"max": "lyra_2"}
    assert set(get("followed.json")) == {"b"}


def test_compte_deconnecte_depuis():
    """Absent de Navidrome mais jamais effacé : ses données reviennent, pas ses connexions."""
    d = config.DATA_DIR
    for name, data in (("tokens.json", {"lea": {"t": "1"}}), ("prefs.json", {"lea": {"lang": "fr"}}),
                       ("feed.json", {"lea": [{"id": "w1"}]})):
        (d / name).write_text(json.dumps(data))
    made = backup.create()
    (d / "gone.json").write_text(json.dumps({"lea": {"ts": 100, "back": True, "kept": True}}))
    backup.restore(made)
    assert backup.apply_waiting()
    assert json.loads((d / "tokens.json").read_text()) == {}
    assert json.loads((d / "prefs.json").read_text()) == {"lea": {"lang": "fr"}}
    assert json.loads((d / "feed.json").read_text())["lea"]
