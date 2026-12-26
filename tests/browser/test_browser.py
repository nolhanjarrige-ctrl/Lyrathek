"""Le vrai site dans un vrai navigateur, devant un faux Navidrome.

Sauté sans Node.js, sans Playwright ou sans son Chromium :
npm install --global playwright && npx playwright install chromium
"""
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import navidrome
import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
PROBE = "require('fs').accessSync(require('playwright').chromium.executablePath())"


def node_env():
    env = dict(os.environ)
    if "NODE_PATH" not in env and (npm := shutil.which("npm")):       # où npm met les outils globaux
        env["NODE_PATH"] = subprocess.run([npm, "root", "-g"], capture_output=True, text=True).stdout.strip()
    return env


def ready():
    return bool(shutil.which("node")) and not subprocess.run(
        ["node", "-e", PROBE], cwd=HERE, env=node_env(), capture_output=True).returncode


pytestmark = pytest.mark.skipif(not ready(), reason="Playwright absent")


@pytest.fixture(scope="module")
def lyra(tmp_path_factory):
    """lyra(**réglages) -> (adresse, dossier) d'un Lyrathek lancé pour le test."""
    running = []

    def launch(**settings):
        box = tmp_path_factory.mktemp("site")
        (box / "music").mkdir()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        env = {k: v for k, v in os.environ.items() if not k.startswith("LYRA_")}
        env |= {"LYRA_CONFIG": str(box / "lyra.env"), "LYRA_DATA_DIR": str(box / "data"),
                "LYRA_MUSIC_DIR": str(box / "music"), "LYRA_BIND": "127.0.0.1", "LYRA_PORT": str(port),
                "LYRA_ARTIST_COUNTRIES": "0", "LYRA_SHAZAM_FIRST": "0", "no_proxy": "127.0.0.1", **settings,
                "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}"}       # yt-dlp
        with (box / "journal").open("w") as log:
            p = subprocess.Popen([sys.executable, "-m", "lyra"], cwd=ROOT, env=env, stdout=log, stderr=log)
        running.append(p)
        base = f"http://127.0.0.1:{port}"
        for _ in range(100):
            try:
                urllib.request.build_opener(urllib.request.ProxyHandler({})).open(base + "/icon.svg", timeout=2).close()
                return base, box
            except OSError:
                time.sleep(0.1)
        pytest.fail((box / "journal").read_text())
    yield launch
    for p in running:
        p.terminate()
        p.wait(10)


@pytest.fixture(scope="module")
def site(lyra):
    server, url = navidrome.start()
    yield lyra(LYRA_NAVIDROME_URL=url, LYRA_NAVIDROME_USER="ana", LYRA_NAVIDROME_PASSWORD="motdepasse-ana",
               LYRA_ADMINS="ana", LYRA_UPLOAD_MAX_MB="1", LYRA_LISTEN_URL="http://musique.example")[0]
    server.shutdown()


def play(base, scenario, **env):
    got = subprocess.run(["node", str(HERE / "site.js"), base, scenario], env={**node_env(), **env},
                         capture_output=True, text=True, timeout=120)
    assert got.returncode == 0, got.stderr


@pytest.mark.parametrize("scenario", ["connexion", "onglets", "lecture", "bibliotheque", "recherche", "telephone", "simple", "depart",
                                      "largeurs", "version", "melange", "envoi", "fil", "erreurs", "barre", "clavier",
                                      "graphiques", "etroit", "panne"])
def test_site(site, scenario):
    play(site, scenario)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg absent")
def test_tags(lyra):
    server, url = navidrome.start()
    base, box = lyra(LYRA_NAVIDROME_URL=url, LYRA_NAVIDROME_USER="ana", LYRA_NAVIDROME_PASSWORD="motdepasse-ana", LYRA_ADMINS="ana",
                     https_proxy="http://127.0.0.1:9", HTTPS_PROXY="http://127.0.0.1:9")          # sans Internet
    for n, title in enumerate(("Midi (Lyrics)", "Soir (Lyrics)")):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=f={300 + 99 * n}:duration=2",
                        "-metadata", f"title={title}", "-metadata", "artist=Zed", str(box / f"music/{n}.mp3")], check=True)
    play(base, "tags")
    server.shutdown()


def test_assistant(lyra):
    base, box = lyra()
    play(base, "assistant", SETUP_CODE=(box / "data/setup-code").read_text().strip())
