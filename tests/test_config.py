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
