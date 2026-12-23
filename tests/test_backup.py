import json
import sqlite3
import zipfile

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
