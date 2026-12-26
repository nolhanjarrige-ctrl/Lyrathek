import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

# Les réglages sont lus à l'import : ils doivent être posés avant.
ROOT = Path(tempfile.mkdtemp(prefix="lyra-tests-"))
(ROOT / "music").mkdir()
os.environ.update({
    "LYRA_CONFIG": str(ROOT / "absent.env"),
    "LYRA_DATA_DIR": str(ROOT / "data"),
    "LYRA_MUSIC_DIR": str(ROOT / "music"),
    "LYRA_NAVIDROME_URL": "http://127.0.0.1:9",      # personne n'y répond
    "LYRA_NAVIDROME_USER": "admin",
    "LYRA_NAVIDROME_PASSWORD": "secret",
    "LYRA_DOWNLOADS": "1",
})
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from serveur import ask, ports  # noqa: E402, F401 (une fois les réglages posés)


@pytest.fixture
def sound(tmp_path):
    """sound(secondes) -> un vrai MP3 de cette durée."""
    def make(seconds=3, name="son.mp3"):
        out = tmp_path / name
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                        f"sine=duration={seconds}", str(out)], check=True)
        return out
    return make


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    from lyra import config
    from lyra.music import details, notify, pace
    import shutil
    for d in (config.MUSIC_DIR, config.DATA_DIR):
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
    config.TMP_DIR.mkdir()
    notify.set_notifier(None)
    pace._DONE.clear()
    monkeypatch.setattr(details, "_get", lambda url: {})      # ni iTunes ni Deezer pendant les tests


@pytest.fixture
def stores():
    """Les fichiers de lyra/jobs/store.py, vides avant et après ; « lea » et « tom » sont connectés."""
    from lyra.jobs import store
    kept = [x for x in vars(store).values() if isinstance(x, (store.Store, store.Feed))]
    for x in kept:
        x.data = {}
    store.TOKENS.data = {u: {"t": "t", "s": "s"} for u in ("lea", "tom")}
    yield store
    for x in kept:
        x.data = {}
