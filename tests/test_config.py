import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from lyra import config

ROOT = Path(__file__).resolve().parent.parent


def load(expr, **env):
    clean = {k: v for k, v in os.environ.items() if not k.startswith("LYRA_")}
    return subprocess.run([sys.executable, "-c", f"from lyra import config; print({expr})"],
                          cwd=ROOT, env={**clean, **env}, capture_output=True, text=True)


def test_fichier_puis_environnement(tmp_path):
    f = tmp_path / "lyra.env"
    f.write_text('# x\nLYRA_PORT=9000\nLYRA_PLAYLIST_NAME="Mes sons"\nLYRA_NIGHT_HOUR=\n')
    r = load("config.PORT, config.PLAYLIST_NAME, config.NIGHT_HOUR", LYRA_CONFIG=str(f))
    assert r.stdout.strip() == "9000 Mes sons 5"
    r = load("config.PORT", LYRA_CONFIG=str(f), LYRA_PORT="9100")
    assert r.stdout.strip() == "9100"


def test_mot_de_passe_avec_des_espaces(tmp_path):
    """L'assistant l'écrit entre guillemets : il est relu tel quel."""
    f = tmp_path / "lyra.env"
    f.write_text('LYRA_NAVIDROME_PASSWORD=" secret "\nLYRA_NAVIDROME_USER=" jo "\n')
    show = "repr(config.NAVIDROME_PASSWORD), repr(config.NAVIDROME_USER)"
    assert load(show, LYRA_CONFIG=str(f)).stdout.strip() == "' secret ' 'jo'"
    assert load(show, LYRA_CONFIG=str(f), LYRA_NAVIDROME_PASSWORD="x ").stdout.strip() == "'x' 'jo'"


def test_valeur_fausse_expliquee():
    r = load("1", LYRA_CONFIG="/absent", LYRA_PORT="abc")
    assert r.returncode != 0 and "LYRA_PORT=abc" in r.stderr and "Traceback" not in r.stderr


def test_rien_de_rempli_tout_est_dit():
    r = load("*config.problems(), sep='|'", LYRA_CONFIG="/absent", LYRA_DATA_DIR="/proc/lyra")
    for word in ("LYRA_NAVIDROME_URL", "LYRA_NAVIDROME_USER", "LYRA_NAVIDROME_PASSWORD",
                 "dossier de musique", "/proc/lyra"):
        assert word in r.stdout


def test_exemple_a_jour():
    """Chaque réglage du code est décrit dans lyra.env.example, et inversement."""
    code = set(re.findall(r'_(?:str|int|bool|names|networks|choice)\("(LYRA_\w+)"',
                          (ROOT / "lyra/config.py").read_text()))
    doc = set(re.findall(r"^#?(LYRA_\w+)=", (ROOT / "lyra.env.example").read_text(), re.M))
    assert code == doc


def test_secret_garde_et_protege():
    a = config.secret()
    assert a == config.secret() and len(a) >= 32
    assert (config.DATA_DIR / "secret").stat().st_mode & 0o777 == 0o600


def test_rien_de_personnel():
    """Aucune adresse ni chemin d'une installation particulière dans le dépôt."""
    bad = re.compile(r"192\.168\.|/opt/|/mnt/|nextcloud|webdav|telegram|paperclip", re.I)
    for p in ROOT.rglob("*"):
        if p.suffix in (".py", ".html", ".md", ".example", ".txt") and ".git" not in p.parts \
                and p != Path(__file__).resolve() and "venv" not in p.parts:
            assert not bad.search(p.read_text(encoding="utf-8")), p


def test_save_garde_le_reste(tmp_path, monkeypatch):
    f = tmp_path / "sous" / "lyra.env"
    monkeypatch.setattr(config, "CONFIG_FILE", f)
    monkeypatch.setattr(config, "_FILE", {})
    config.save({"LYRA_PORT": "9000"})
    f.write_text("# note\n#LYRA_MODE=full\nLYRA_PORT=1\nLYRA_PORT=2\n")
    config.save({"LYRA_PORT": "9000", "LYRA_MODE": "simple", "LYRA_NAVIDROME_PASSWORD": ' a"b\'#=é '})
    got = config.parse(f.read_text())
    assert got == {"LYRA_PORT": "9000", "LYRA_MODE": "simple", "LYRA_NAVIDROME_PASSWORD": ' a"b\'#=é '}
    assert f.read_text().startswith("# note\n") and f.stat().st_mode & 0o777 == 0o600
    with pytest.raises(ValueError):
        config.save({"LYRA_MODE": "simple\nLYRA_ADMINS=x"})


def test_fichier_du_bloc_notes_de_windows(tmp_path, monkeypatch):
    """Marque invisible au début, et retours à la ligne de Windows."""
    f = tmp_path / "lyra.env"
    f.write_bytes("\ufeffLYRA_PORT=9000\r\nLYRA_MODE=simple\r\n".encode())
    assert load("config.PORT, config.MODE", LYRA_CONFIG=str(f)).stdout.strip() == "9000 simple"
    monkeypatch.setattr(config, "CONFIG_FILE", f)
    monkeypatch.setattr(config, "_FILE", {})
    config.save({"LYRA_PORT": "9100"})
    assert f.read_text() == 'LYRA_PORT="9100"\nLYRA_MODE=simple\n'


def test_fichier_illisible_explique(tmp_path):
    f = tmp_path / "lyra.env"
    f.write_bytes("LYRA_PLAYLIST_NAME=été\n".encode("latin-1"))
    r = load("1", LYRA_CONFIG=str(f))
    assert r.returncode and "illisible" in r.stderr and "Traceback" not in r.stderr


def test_mot_de_passe_garde_tel_quel(tmp_path, monkeypatch):
    f = tmp_path / "lyra.env"
    monkeypatch.setattr(config, "CONFIG_FILE", f)
    monkeypatch.setattr(config, "_FILE", {})
    password = " pa\x85ss\u2028 "
    config.save({"LYRA_NAVIDROME_PASSWORD": password})
    assert load("ascii(config.NAVIDROME_PASSWORD)", LYRA_CONFIG=str(f)).stdout.strip() == ascii(password)


@pytest.mark.parametrize("mot, actif", [("1", True), ("Oui", True), ("on", True), ("n", False), ("disabled", False),
                                        ("NON", False), ("peut-être", False)])
def test_un_mot_inconnu_n_active_rien(mot, actif):
    r = load("config.DOWNLOADS", LYRA_CONFIG="/absent", LYRA_DOWNLOADS=mot)
    assert r.stdout.strip() == str(actif)
    assert ("n'est pas compris" in r.stderr) == (mot == "peut-être")


def test_nombre_trop_grand_explique():
    assert "de 1 à 65535" in load("1", LYRA_CONFIG="/absent", LYRA_PORT="70000").stderr


def test_le_dossier_temporaire_ne_vide_que_le_sien(tmp_path):
    """Le démarrage efface les restes de téléchargements, jamais ce que la personne a mis là."""
    music = tmp_path / "music"
    (music / "Zaz").mkdir(parents=True)
    (music / "Zaz" / "son.mp3").write_text("x")
    old = music / ".lyrathek-tmp" / "web_reste.mp3"
    old.parent.mkdir()
    old.write_text("x")
    clean = {k: v for k, v in os.environ.items() if not k.startswith("LYRA_")}
    r = subprocess.run([sys.executable, "-c", "import os\nfrom lyra.server import app\n"      # _exit : les tâches de fond tournent
                        "app.ThreadingHTTPServer = lambda *a: os._exit(0)\napp.main()"],
                       cwd=ROOT, capture_output=True, text=True, env={
        **clean, "LYRA_CONFIG": "/absent", "LYRA_DATA_DIR": str(tmp_path / "data"), "LYRA_YTDLP": sys.executable,
        "LYRA_MUSIC_DIR": str(music), "LYRA_TMP_DIR": str(music), "LYRA_NAVIDROME_URL": "http://127.0.0.1:9",
        "LYRA_NAVIDROME_USER": "a", "LYRA_NAVIDROME_PASSWORD": "b"})
    assert r.returncode == 0, r.stderr
    assert (music / "Zaz" / "son.mp3").exists() and not old.exists()
    assert load("config.TMP_DIR", LYRA_CONFIG="/absent", LYRA_DATA_DIR="/d").stdout.strip() == "/d/tmp"
