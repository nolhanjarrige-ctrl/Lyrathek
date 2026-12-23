import json
import shutil
from pathlib import Path

import pytest
from mutagen.easyid3 import EasyID3

from lyra import config, core

HIT = {"title": "Titan", "artist": "NOMAD", "album": "Titan EP", "cover": None,
       "videoId": "abcdefghijk", "conf": 95, "sure": True}


@pytest.fixture
def flow(sound, monkeypatch):
    """Tout est vrai (tags, rangement, historique) sauf Internet."""
    said = []
    core.set_notifier(lambda user, text, buttons=None: said.append((user, text, buttons)))
    src = sound(3)

    def download(_specs, outdir):
        return Path(shutil.copy(src, Path(outdir) / "dl_abcdefghijk.mp3"))
    monkeypatch.setattr(core, "download_audio", download)
    monkeypatch.setattr(core, "find_cover", lambda *a: (None, None))
    monkeypatch.setattr(core, "already_owned", lambda *a, **k: None)
    monkeypatch.setattr(core, "taste_kind", lambda *a: None)

    def resolves(meta):
        monkeypatch.setattr(core, "resolve_metadata", lambda *a, **k:
                            {**meta, "candidates": [dict(meta), {**meta, "title": "Titan (Live)"}]})
    resolves(HIT)
    return said, resolves


def files():
    return sorted(str(p.relative_to(config.MUSIC_DIR)) for p in config.MUSIC_DIR.rglob("*.mp3"))


def test_sur_range_tout_de_suite(flow):
    said, _ = flow
    assert core.process_track("lea", "NOMAD", "Titan") == "ok"
    assert files() == ["NOMAD/Titan EP/NOMAD - Titan.mp3"]
    tags = EasyID3(config.MUSIC_DIR / files()[0])
    assert (tags["artist"], tags["title"], tags["album"]) == (["NOMAD"], ["Titan"], ["Titan EP"])
    assert core._load_added()[0]["user"] == "lea"
    assert said[-1][1].startswith("✅ Ajouté")


def test_deux_fois_le_meme(flow):
    core.process_track("lea", "NOMAD", "Titan")
    assert core.process_track("tom", "NOMAD", "Titan") == "owned"
    # le second ne devient pas propriétaire du morceau du premier
    assert [e["user"] for e in core._load_added()] == ["lea"]


def test_pas_sur_demande_puis_range_le_choix(flow):
    said, resolves = flow
    resolves({**HIT, "conf": 60, "sure": False})
    assert core.process_track("lea", None, "titan") == "quarantine"
    assert files() == []
    pid, info = next(iter(core._load_pending().items()))
    assert info["user"] == "lea"
    assert [b["data"] for b in said[-1][2]] == [f"pk:{pid}:0", f"pk:{pid}:1", f"no:{pid}"]
    core.pick_pending("lea", pid, 1)
    assert files() == ["NOMAD/Titan EP/NOMAD - Titan (Live).mp3"]
    assert core._load_pending() == {}


def en_attente(flow):
    _, resolves = flow
    resolves({**HIT, "conf": 60, "sure": False})
    assert core.process_track("lea", "NOMAD", "Titan", download_specs=["https://x"]) == "quarantine"
    return next(iter(core._load_pending()))


def test_lien_pas_sur_valide(flow):
    pid = en_attente(flow)
    assert files() == []
    core.validate_pending("lea", pid)
    assert files() == ["NOMAD/Titan EP/NOMAD - Titan.mp3"]
    assert core._load_pending() == {} and list(core.PENDING_DIR.iterdir()) == []


def test_rangement_impossible_garde_le_morceau(flow, monkeypatch):
    pid = en_attente(flow)
    with monkeypatch.context() as m:
        m.setattr(core.library, "add", lambda *a: (_ for _ in ()).throw(
            OSError(28, "No space left on device")))
        core.validate_pending("lea", pid)
    assert "plus de place" in flow[0][-1][1]
    core.validate_pending("lea", pid)                 # place libérée : ça repart
    assert files() == ["NOMAD/Titan EP/NOMAD - Titan.mp3"]


def test_corrige(flow):
    pid = en_attente(flow)
    flow[1]({**HIT, "title": "Lift Off", "album": None})
    assert core.correct_pending("lea", pid, "NOMAD - Lift Off")
    assert files() == ["NOMAD/Lift Off/NOMAD - Lift Off.mp3"]


def test_abandonne(flow):
    pid = en_attente(flow)
    core.discard_pending("lea", pid)
    assert files() == [] and list(core.PENDING_DIR.iterdir()) == []


def test_retire(flow):
    core.process_track("lea", "NOMAD", "Titan")
    rid = core._load_added()[0]["id"]
    assert core.do_undo(rid).startswith("🗑")
    assert files() == []
    assert (config.TRASH_DIR / "NOMAD/Titan EP/NOMAD - Titan.mp3").exists()
    assert "Déjà retiré" in core.do_undo(rid)


def test_titres_japonais_ne_se_confondent_pas(monkeypatch):
    core._save_added([{"id": "1", "ts": 9e12, "user": "lea", "artist": "宇多田ヒカル",
                       "title": "桜流し", "path": "x", "undone": False}])
    monkeypatch.setattr(core, "nd_call", lambda *a, **k: {})
    assert core.already_owned("米津玄師", "感電") is None
    assert core.already_owned("宇多田ヒカル", "桜流し")


def test_attente_enregistree_sans_reference_circulaire(flow):
    en_attente(flow)
    json.loads(core.PENDING_FILE.read_text())
