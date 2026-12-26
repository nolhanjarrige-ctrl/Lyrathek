"""Installation, mise à jour, retour en arrière et sauvegarde, dans un faux serveur : un dossier
(LYRA_ROOT) et des commandes de Debian remplacées par celles de tests/faux. Le code de Lyrathek,
lui, est le vrai : le site démarre et répond."""
import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

import pytest

from lyra import config

REPO = Path(__file__).resolve().parent.parent
BEFORE = "6c95c94"                   # 0.4.1 : la commande lyra déjà installée chez les gens
BROKEN = """import sys
if len(sys.argv) == 1:               # le site abîme les données, puis s'arrête
    from lyra import config
    (config.DATA_DIR / "prefs.json").write_text("{}")
    (config.DATA_DIR / "queue.json").unlink(missing_ok=True)
    (config.DATA_DIR / "nouveau.json").write_text("{}")
    sys.exit("version cassée")
"""


class Server:
    def __init__(self, tmp):
        self.root = tmp / "serveur"
        self.tmp = tmp
        for d in ("run/systemd/system", "etc/systemd/system", "etc/lyra", "etc/navidrome", "usr/local/bin",
                  "usr/bin", "var/log", "var/lib/navidrome", "music", "publie", "stub"):
            (self.root / d).mkdir(parents=True)
        (self.root / "python").write_text("3.11")
        stubs = {f: f for f in ("id", "install", "runuser", "dpkg-query", "curl", "navidrome", "python3", "systemctl")}
        stubs |= dict.fromkeys(("apt-get", "chown", "groupadd", "useradd", "usermod", "journalctl"), "rien")
        for name, target in stubs.items():
            (self.root / "stub" / name).symlink_to(REPO / "tests" / "faux" / target)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.host = "127.0.0.1"
        self.data = self.root / "var/lib/lyra"
        self.base = self.root / "opt/lyra"
        self.settings = self.root / "etc/lyra/lyra.env"
        self.settings.write_text(f"LYRA_DATA_DIR={self.data}\nLYRA_PORT={self.port}\n")
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("LYRA_")}
        self.env |= {"PATH": f"{self.root}/stub:{os.environ['PATH']}", "LYRA_ROOT": str(self.root),
                     "LYRA_LANGUAGE": "en", "PYTHON": sys.executable, "PYTHONDONTWRITEBYTECODE": "1",
                     "LYRA_WITH_NAVIDROME": "0", "TMPDIR": str(tmp)}

    def source(self, version, main=None, rev=None):
        """Le code d'une version, dans un dossier et dans une archive comme celles de GitHub."""
        src = self.tmp / f"v{version}"
        src.mkdir()
        if rev:
            tar = subprocess.run(["git", "-C", REPO, "archive", rev], capture_output=True)
            if tar.returncode:
                pytest.skip("historique git absent")
            subprocess.run(["tar", "-x", "-C", src], input=tar.stdout, check=True)
            # Cette version-là ne connaît pas LYRA_ROOT : ses chemins sont changés dans son code
            for f in [*(src / "install").glob("*"), src / "lyra/config.py"]:
                if f.is_file():
                    f.write_text(re.sub(r"(?<![\w$}.])/(?=(opt/lyra|var/(lib|log|backups)|etc/(lyra|navidrome|systemd)"
                                        r"|run/|music\b|usr/local/bin/lyra|usr/bin/lyra))", f"{self.root}/", f.read_text()))
        else:
            for name in ("install", "lyra", "requirements.txt", "requirements-ytdlp.txt", "lyra.env.example"):
                if (REPO / name).is_dir():
                    shutil.copytree(REPO / name, src / name, ignore=shutil.ignore_patterns("__pycache__"))
                else:
                    shutil.copy(REPO / name, src / name)
        init = src / "lyra/__init__.py"
        init.write_text(re.sub(r'__version__ = ".*"', f'__version__ = "{version}"', init.read_text()))
        if main:
            entry = src / "lyra/__main__.py"
            entry.write_text(main + entry.read_text())
        with tarfile.open(self.tmp / f"v{version}.tar.gz", "w:gz") as t:
            t.add(src, "lyra")
        return src

    def publish(self, version):
        data = (self.tmp / f"v{version}.tar.gz").read_bytes()
        (self.root / "publie/lyrathek.tar.gz").write_bytes(data)
        (self.root / "publie/SHA256SUMS").write_text(f"{hashlib.sha256(data).hexdigest()}  lyrathek.tar.gz\n")
        (self.root / "publie/version").write_text(version)

    def start(self, *args):
        return subprocess.Popen(["bash", *map(str, args)], env=self.env, cwd=self.tmp, text=True,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                start_new_session=True)

    def run(self, *args, rc=0):
        p = self.start(*args)
        out = p.communicate(timeout=50)[0]
        if rc is not None:
            log = self.root / "var/log/lyra-install.log"
            assert p.returncode == rc, out + (log.read_text() if log.exists() else "")
        return out

    def install(self, version, **kw):
        return self.run(self.source(version, **kw) / "install/install.sh")

    def lyra(self, *args, rc=0):
        return self.run(self.base / "current/install/lyra", *args, rc=rc)

    def update(self, version, rc=0):
        return self.lyra("update", self.tmp / f"v{version}.tar.gz", rc=rc)

    def cut(self, when):
        (self.root / "coupure").write_text(when)

    def current(self):
        return self.base.joinpath("current").resolve().name.split("-")[0]

    def up(self):
        """La version qui répond."""
        with urllib.request.urlopen(f"http://{self.host}:{self.port}/api/status", timeout=5) as r:
            assert "status" in json.load(r)
        return self.current()

    def read(self, name):
        return json.loads((self.data / name).read_text())

    def write(self, name, value):
        (self.data / name).write_text(json.dumps(value))

    def note(self):
        return json.loads((self.base / "update.json").read_text())["result"]


@pytest.fixture
def server(tmp_path):
    s = Server(tmp_path)
    yield s
    try:
        os.kill(int((s.root / "site.pid").read_text()), signal.SIGKILL)
    except (OSError, ValueError):
        pass


def fill(s):
    s.write("prefs.json", {"lea": {"mode": "simple"}})
    s.write("queue.json", {"lots": [], "later": [[1e12, "lea", "job_text", ["x"]]]})


def intact(s):
    assert s.read("prefs.json") == {"lea": {"mode": "simple"}}
    assert s.read("queue.json")["later"][0][1] == "lea"
    assert not (s.data / "nouveau.json").exists()
    assert not (s.base / "mise-a-jour-en-cours").exists()


# --- Réglages ------------------------------------------------------------------------------

CASES = ["LYRA_PORT=8100", 'LYRA_PORT="8100"', "LYRA_PORT='8100'", "LYRA_PORT = 8100", "  LYRA_PORT=8100  ",
         'LYRA_PORT = "8100" ', "LYRA_PORT=\" 8100 \"", "#LYRA_PORT=8100", "# LYRA_PORT=8100", "LYRA_PORT=",
         "LYRA_PORT=1\nLYRA_PORT=2", "LYRA_PORT=8100\r\nLYRA_BIND=::1\r\n", "\ufeffLYRA_PORT=8100",
         "\ufeff# titre\nLYRA_PORT=8100", "LYRA_PORT=\"8100", "LYRA_PORT='a\"b'", "LYRA_PORT=a=b", "XLYRA_PORT=8100",
         "LYRA_PORT\t=\t8100", "LYRA_PORT=8100 # port", "LYRA_PORT=é « $HOME `x` » \\n", ""]


@pytest.mark.parametrize("text", CASES)
def test_reglages_lus_comme_le_site(text, server):
    server.settings.write_bytes(text.encode())
    out = server.run("-c", f". '{REPO}/install/common.sh'; setting LYRA_PORT")
    assert out.removesuffix("\n") == config.parse(text).get("LYRA_PORT", "").strip()


@pytest.mark.parametrize("bind, url", [("", "127.0.0.1"), ("0.0.0.0", "127.0.0.1"), ("127.0.0.2", "127.0.0.2"),
                                       ("::", "[::1]"), ("fd00::1", "[fd00::1]")])
def test_adresse_interrogee(bind, url, server):
    server.settings.write_text(f"LYRA_BIND = '{bind}'\n")
    out = server.run("-c", f". '{REPO}/install/common.sh'; site_url")
    assert out == f"http://{url}:8095\n"


# --- Installation et mise à jour -------------------------------------------------------------

def test_installer_mettre_a_jour_revenir(server):
    s = server
    s.install("1.0")
    assert s.up() == "1.0"
    assert "already up to date" in s.run(s.tmp / "v1.0/install/install.sh")
    fill(s)
    s.source("1.1")
    # Une adresse précise, des espaces et des guillemets : la version neuve est bien vue vivante
    s.settings.write_text(f"LYRA_DATA_DIR = '{s.data}'\nLYRA_PORT = '{s.port}'\nLYRA_BIND='127.0.0.2'\n")
    s.host = "127.0.0.2"
    s.update("1.1")
    assert s.up() == "1.1"
    intact(s)
    assert "is waiting" in s.lyra("status")
    # Dix nuits plus tard, les données d'avant sont toujours là
    for _ in range(12):
        s.run("-c", f". '{s.base}/current/install/common.sh'; as_lyra backup")
    s.write("prefs.json", {"lea": {"mode": "full"}})
    s.lyra("rollback", "--data")
    assert s.up() == "1.0"
    assert s.read("prefs.json") == {"lea": {"mode": "simple"}}
    s.lyra("rollback")
    assert s.up() == "1.1"


def test_version_cassee(server):
    """Tout revient, la file d'attente et les derniers changements compris, et la mise à jour
    automatique ne la reprend pas."""
    s = server
    s.install("1.0")
    s.source("1.1")
    s.update("1.1")
    kept = (s.base / "avant-mise-a-jour").read_text()
    fill(s)
    s.source("1.2", main=BROKEN)
    s.publish("1.2")
    s.settings.write_text(s.settings.read_text() + "LYRA_AUTO_UPDATE = 'oui'\n")
    s.lyra("auto-update", rc=1)
    assert s.up() == "1.1" and s.note() == "refused"
    intact(s)
    assert len(list((s.base / "versions").iterdir())) == 2
    # « lyra rollback --data » mène toujours à la 1.0
    assert (s.base / "avant-mise-a-jour").read_text() == kept and Path(kept.strip()).exists()
    assert (s.base / "previous").resolve().name.startswith("1.0-")
    log = (s.root / "systemctl.log").read_text()
    s.lyra("auto-update")
    assert (s.root / "systemctl.log").read_text() == log      # la nuit suivante : rien
    assert s.update("1.2", rc=3).count("nothing is lost") == 1  # demandée à la main : nouvel essai


def test_plus_rien_ne_demarre(server):
    """L'ancienne version non plus : code 3, pour ne pas recommencer chaque nuit."""
    s = server
    s.install("1.0")
    s.source("1.1", main=BROKEN)
    entry = s.base / "current/lyra/__main__.py"
    entry.write_text(BROKEN + entry.read_text())
    assert "no longer starts" in s.update("1.1", rc=3)
    assert (s.base / "version-refusee").read_text().strip() == "1.1"


@pytest.mark.parametrize("when, broken", [("stop lyra", False), ("daemon-reload", False),
                                          ("daemon-reload", True), ("start lyra", True)])
def test_coupure(server, when, broken):
    s = server
    s.install("1.0")
    fill(s)
    s.source("1.1", main=BROKEN if broken else None)
    s.cut(when)
    s.update("1.1", rc=-signal.SIGKILL)
    assert (s.base / "mise-a-jour-en-cours").exists()
    if when == "daemon-reload" and not broken:   # sans rien demander : la nuit suivante
        s.lyra("auto-update")
        assert s.note() == "ok"
    else:
        s.update("1.1", rc=3 if broken else 0)
    assert s.up() == ("1.0" if broken else "1.1")
    intact(s)


def test_coupure_puis_retour(server):
    s = server
    s.install("1.0")
    fill(s)
    s.source("1.1")
    s.cut("daemon-reload")
    s.update("1.1", rc=-signal.SIGKILL)
    s.lyra("rollback", "--data")
    assert s.up() == "1.0"
    assert s.read("prefs.json") == {"lea": {"mode": "simple"}}
    assert not (s.base / "mise-a-jour-en-cours").exists()


def test_sauvegarde_impossible(server):
    s = server
    s.install("1.0")
    fill(s)
    s.source("1.1", main="import sys\nif sys.argv[1:2] == ['backup']: sys.exit('disque plein')\n")
    s.update("1.1", rc=1)
    assert s.up() == "1.0"
    intact(s)


def test_telechargement_rate(server):
    s = server
    s.install("1.0")
    s.source("1.1")
    (s.root / "panne-pip").touch()
    s.update("1.1", rc=1)
    assert [v.name.split("-")[0] for v in (s.base / "versions").iterdir()] == ["1.0"]
    assert s.up() == "1.0"
    (s.root / "panne-pip").unlink()
    s.update("1.1")
    assert s.up() == "1.1"


@pytest.mark.parametrize("how", ["update", "auto-update"])
def test_debian_change_de_python(server, how):
    s = server
    s.install("1.0")
    fill(s)
    s.lyra("backup", s.tmp / "avant.tar.gz")
    (s.root / "python").write_text("3.13")
    s.run("-c", "systemctl stop lyra")
    if how == "update":
        s.update("1.0")
    else:
        s.lyra("auto-update")                    # même sans mises à jour automatiques
    assert s.up() == "1.0"
    intact(s)
    assert "yt-dlp 2026.1" in s.lyra("status")
    assert "already up to date" in s.update("1.0")
    assert "no longer works" in s.lyra("rollback", rc=1)
    (s.root / "python").write_text("3.14")
    s.run(s.base / "current/install/update-ytdlp")
    s.lyra("update", s.tmp / "v1.0.tar.gz")
    assert s.up() == "1.0"


def test_demande_du_site_pendant_une_mise_a_jour(server):
    s = server
    s.install("1.0")
    s.publish("1.0")
    ask = s.root / "etc/lyra/update-request"
    ask.touch()
    with open(s.root / "run/lyra-update.lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        assert "already running" in s.update("1.0", rc=1)
        p = s.start(s.base / "current/install/lyra", "auto-update")
        time.sleep(1)
        assert p.poll() is None                  # elle attend, sans échouer en boucle
    assert p.wait(20) == 0
    assert not ask.exists() and s.note() == "same"


def test_depuis_la_version_installee_chez_les_gens(server):
    """L'ancienne commande lyra installe la nouvelle version ; la nouvelle sait revenir."""
    s = server
    s.env["LYRA_CONFIG"] = str(s.settings)
    s.install("0.4.1", rev=BEFORE)
    fill(s)
    s.source("0.5.0")
    s.publish("0.5.0")
    (s.root / "etc/lyra/update-request").touch()
    s.lyra("auto-update")
    assert s.up() == "0.5.0" and s.note() == "ok"
    intact(s)
    s.write("prefs.json", {"lea": {"mode": "full"}})
    s.lyra("rollback", "--data")
    assert s.up() == "0.4.1"
    assert s.read("prefs.json") == {"lea": {"mode": "simple"}}
    s.lyra("rollback")                           # cette fois avec l'ancienne commande
    assert s.up() == "0.5.0"


def test_ancienne_commande_et_version_cassee(server):
    s = server
    s.env["LYRA_CONFIG"] = str(s.settings)
    s.install("0.4.1", rev=BEFORE)
    fill(s)
    s.source("0.5.0", main=BROKEN)
    s.publish("0.5.0")
    (s.root / "etc/lyra/update-request").touch()
    s.lyra("auto-update", rc=1)
    assert s.up() == "0.4.1" and s.note() == "refused"
    intact(s)


# --- Sauvegarde complète --------------------------------------------------------------------

def with_navidrome(s):
    (s.root / "etc/lyra/navidrome-inclus").touch()
    (s.root / "etc/navidrome/navidrome.toml").write_text('Address = "0.0.0.0"\n')
    (s.root / "var/lib/navidrome/navidrome.db").write_text("base")


def test_sauvegarder_restaurer(server):
    s = server
    s.install("1.0")
    with_navidrome(s)
    fill(s)
    folder = s.tmp / "musique"
    folder.mkdir()
    folder.chmod(0o755)
    s.lyra("backup", folder / "a.tar.gz")
    s.lyra("backup", folder)
    s.lyra("backup", s.tmp / "neuf/b.tar.gz")
    assert folder.stat().st_mode & 0o777 == 0o755            # un dossier déjà là ne change pas
    assert (s.tmp / "neuf").stat().st_mode & 0o777 == 0o700
    assert [p.stat().st_mode & 0o777 for p in folder.iterdir()] == [0o600, 0o600]
    s.write("prefs.json", {})
    (s.root / "var/lib/navidrome/navidrome.db").write_text("autre")
    s.lyra("restore", folder / "a.tar.gz")
    assert s.up() == "1.0"
    assert s.read("prefs.json") == {"lea": {"mode": "simple"}}
    assert (s.root / "var/lib/navidrome/navidrome.db").read_text() == "base"


def test_navidrome_en_panne(server):
    s = server
    s.install("1.0")
    with_navidrome(s)
    fill(s)
    s.lyra("backup", s.tmp / "a.tar.gz")
    s.write("prefs.json", {"lea": {"mode": "full"}})
    (s.root / "var/lib/navidrome/navidrome.db").write_text("d'aujourd'hui")
    (s.root / "panne").touch()
    assert "could not be backed up" in s.lyra("backup", s.tmp / "b.tar.gz", rc=1)
    assert not list(s.tmp.glob("b.tar.gz*"))
    out = s.lyra("restore", s.tmp / "a.tar.gz", rc=1)
    assert "nothing has changed" in out and "base abîmée" in out
    assert s.up() == "1.0" and not (s.root / "nd-arrete").exists()
    assert s.read("prefs.json") == {"lea": {"mode": "full"}}
    assert [p.name for p in (s.root / "var/lib/navidrome").iterdir()
            if p.name != "backup"] == ["navidrome.db"]
    assert (s.root / "var/lib/navidrome/navidrome.db").read_text() == "d'aujourd'hui"


# --- Docker ------------------------------------------------------------------------------------

class Updater:
    """docker/updater.sh avec un faux Docker."""
    def __init__(self, tmp):
        self.root, self.process = tmp, None
        for d in ("maj", "data/lyra/backups", "stub"):
            (tmp / d).mkdir(parents=True)
        (tmp / "stub/docker").symlink_to(REPO / "tests/faux/docker")
        (tmp / "stub/hostname").write_text("#!/bin/sh\necho moi\n")
        (tmp / "stub/hostname").chmod(0o755)
        code = (REPO / "docker/updater.sh").read_text()
        code = re.sub(r"(?<![\w}])/(maj|data)\b", rf"{tmp}/\1", code)
        code = code.replace("sleep 10", "sleep .1").replace("sleep 3", "sleep .1").replace("+ 180", "+ 1")
        (tmp / "updater.sh").write_text(code)
        for name in ("conteneur", "etiquette"):
            (tmp / name).write_text("1.0\n")
        (tmp / "marche").touch()
        self.data = tmp / "data/lyra"
        (self.data / "backups/lyra-1.zip").write_text("x")
        self.write = lambda name, value: (self.data / name).write_text(json.dumps(value))
        self.read = lambda name: json.loads((self.data / name).read_text())
        self.base = tmp / "maj"
        fill(self)

    def update(self, version=None):
        """Demande cette version dans le site ; sans elle, relance seulement le programme."""
        if version:
            (self.root / "publie").write_text(version + "\n")
            (self.root / "data/update-request").touch()
        self.process = subprocess.Popen(
            ["sh", self.root / "updater.sh"], start_new_session=True, stdout=subprocess.DEVNULL,
            env={**os.environ, "PATH": f"{self.root}/stub:{os.environ['PATH']}", "FAUX": str(self.root)})
        for _ in range(100):
            time.sleep(.1)
            last = json.loads((self.base / "update.json").read_text() or "null") if (
                self.base / "update.json").exists() else None
            if self.process.poll() is not None or (last and last["result"] != "running"
                                                   and not (self.base / "en-cours").exists()):
                break
        else:
            raise AssertionError("toujours en cours")
        self.stop()
        return last["result"], (self.root / "conteneur").read_text().strip(), (self.root / "marche").exists()

    def stop(self):
        if self.process and self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGKILL)
            self.process.wait()


@pytest.fixture
def updater(tmp_path):
    u = Updater(tmp_path)
    yield u
    u.stop()


def test_docker_mettre_a_jour(updater):
    assert updater.update("1.1") == ("ok", "1.1", True)
    intact(updater)


def test_docker_version_cassee(updater):
    assert updater.update("1.2") == ("refused", "1.0", True)
    intact(updater)
    assert (updater.data / "backups/lyra-1.zip").exists()
    assert (updater.root / "maj/refused").read_text() == "1.2\n"
    assert not (updater.root / "maj/donnees.tar").exists()


@pytest.mark.parametrize("version, end", [("1.1", ("ok", "1.1", True)), ("1.2", ("refused", "1.0", True))])
def test_docker_coupure(updater, version, end):
    (updater.root / "coupure").touch()
    assert updater.update(version) == ("running", "1.0", False)   # le site est resté arrêté
    assert updater.update() == end
    intact(updater)


def test_docker_copie_impossible(updater):
    (updater.root / "panne").touch()
    assert updater.update("1.1") == ("failed", "1.0", True)
    intact(updater)
