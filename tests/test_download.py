"""Lancer yt-dlp : ce qu'on lui demande, comment on l'arrête, ce qu'on dit de ses erreurs."""
import os
import subprocess
import time

import pytest

from lyra.music import download


def test_arreter_arrete_aussi_ses_enfants(tmp_path):
    """Le ffmpeg lancé par yt-dlp ne doit pas continuer seul un direct sans fin."""
    pid = tmp_path / "pid"
    with pytest.raises(subprocess.TimeoutExpired):
        download.run(["sh", "-c", f"sleep 60 & echo $! > {pid}; wait"], timeout=0.5)
    child = f"/proc/{pid.read_text().strip()}"
    for _ in range(50):                          # le temps qu'il disparaisse
        if not os.path.exists(child) or " Z " in open(f"{child}/stat").read():
            return
        time.sleep(0.05)
    raise AssertionError("l'enfant tourne encore")


def test_sortie_illisible(tmp_path):
    p = download.run(["sh", "-c", r"printf 'a\377'; echo non >&2; exit 3"])
    assert (p.returncode, p.stdout, p.stderr) == (3, "a\ufffd", "non\n")


def test_un_seul_morceau_et_pas_de_direct(tmp_path, monkeypatch):
    def fake(cmd, timeout):
        assert "--no-playlist" in cmd and "!is_live" in cmd and cmd[cmd.index("--playlist-items") + 1] == "1"
        (tmp_path / "dl_x.mp3").write_text("x")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(download, "run", fake)
    assert download.ytdlp_once("https://exemple.org/x", tmp_path).name == "dl_x.mp3"


@pytest.mark.parametrize("msg, want", [
    (" \n", "erreur inconnue"), ("", "erreur inconnue"), ("a\nb", "b"),
    ("ERROR: [DRM] The requested site…\nPlease DO NOT open an issue", "introuvable / indisponible")])
def test_raison_d_un_echec(msg, want):
    assert download.fail_reason(msg) == want
