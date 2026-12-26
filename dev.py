#!/usr/bin/env python3
"""Lyrathek sur ta machine pour modifier le code : `python dev.py`, puis http://localhost:8095.

Try Lyrathek on your computer while changing the code. No Navidrome needed: a small fake one
gives a few albums. The site restarts when a Python file changes; for the pages, reload.

Comptes / accounts : ana (admin, motdepasse-ana), bob (motdepasse-bob).
Tout est gardé dans data/dev, à supprimer pour repartir de zéro. Un autre port : `python dev.py 9000`.
Un réglage LYRA_* donné dans l'environnement passe avant ceux d'ici, par exemple LYRA_DOWNLOADS=1.
"""
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tests" / "browser"))
import navidrome  # noqa: E402  (le faux Navidrome des tests)


def stamps():
    return {p: p.stat().st_mtime for pattern in ("*.py", "locales/*.json") for p in (ROOT / "lyra").rglob(pattern)}


def main():
    port = sys.argv[1] if len(sys.argv) > 1 else "8095"
    box = ROOT / "data" / "dev"
    (box / "music").mkdir(parents=True, exist_ok=True)
    _, url = navidrome.start()
    env = {"LYRA_CONFIG": str(box / "lyra.env"), "LYRA_DATA_DIR": str(box / "data"),
           "LYRA_MUSIC_DIR": str(box / "music"), "LYRA_BIND": "127.0.0.1", "LYRA_PORT": port,
           "LYRA_NAVIDROME_URL": url, "LYRA_NAVIDROME_USER": "ana", "LYRA_NAVIDROME_PASSWORD": "motdepasse-ana",
           "LYRA_LISTEN_URL": "http://localhost:4533", "LYRA_DEV": "1", **os.environ}
    env["PATH"] = f"{Path(sys.executable).parent}{os.pathsep}{env.get('PATH', '')}"      # yt-dlp, à côté de ce Python
    print(__doc__, flush=True)
    seen, site = {}, None
    try:
        while True:
            now = stamps()
            if now != seen:                      # une erreur dans le code : on attend la correction
                if site:
                    print("[dev] le code a changé : redémarrage", flush=True)
                    site.terminate()
                    site.wait()
                site, seen = subprocess.Popen([sys.executable, "-m", "lyra"], cwd=ROOT, env=env), now
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        if site:
            site.terminate()
            site.wait()


if __name__ == "__main__":
    main()
