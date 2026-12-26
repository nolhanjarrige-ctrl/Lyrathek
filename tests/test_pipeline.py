import json
import shutil
from pathlib import Path

import pytest
from mutagen.easyid3 import EasyID3

from lyra import config, navidrome
from lyra.jobs import batches, store
from lyra.music import download, history, identify, library, notify, owned, pending, pipeline, tags

HIT = {"title": "Titan", "artist": "NOMAD", "album": "Titan EP", "cover": None,
       "videoId": "abcdefghijk", "conf": 95, "sure": True}


@pytest.fixture
def flow(sound, monkeypatch):
    """Tout est vrai (tags, rangement, historique) sauf Internet."""
    said = []
    notify.set_notifier(lambda user, text, buttons=None: said.append((user, text, buttons)))
    src = sound(3)

    def fake_download(_specs, outdir):
        return Path(shutil.copy(src, Path(outdir) / "dl_abcdefghijk.mp3"))
    monkeypatch.setattr(download, "download_audio", fake_download)
    monkeypatch.setattr(tags, "find_cover", lambda *a: (None, None))
    monkeypatch.setattr(owned, "already_owned", lambda *a, **k: None)
    monkeypatch.setattr(owned, "taste_kind", lambda *a: None)

    def resolves(meta):
        monkeypatch.setattr(identify, "resolve_metadata", lambda *a, **k:
                            {**meta, "candidates": [dict(meta), {**meta, "title": "Titan (Live)"}]})
    resolves(HIT)
    return said, resolves


def files():
    return sorted(str(p.relative_to(config.MUSIC_DIR)) for p in config.MUSIC_DIR.rglob("*.mp3"))


def test_sur_range_tout_de_suite(flow):
    said, _ = flow
    assert pipeline.process_track("lea", "NOMAD", "Titan") == "ok"
    assert files() == ["NOMAD/Titan EP/NOMAD - Titan.mp3"]
    tags = EasyID3(config.MUSIC_DIR / files()[0])
    assert (tags["artist"], tags["title"], tags["album"]) == (["NOMAD"], ["Titan"], ["Titan EP"])
    assert history.load_added()[0]["user"] == "lea"
    assert said[-1][1].startswith("✅ Ajouté")


def test_deux_fois_le_meme(flow):
    pipeline.process_track("lea", "NOMAD", "Titan")
    assert pipeline.process_track("tom", "NOMAD", "Titan") == "owned"
    # le second ne devient pas propriétaire du morceau du premier
    assert [e["user"] for e in history.load_added()] == ["lea"]


def test_pas_sur_demande_puis_range_le_choix(flow):
    said, resolves = flow
    resolves({**HIT, "conf": 60, "sure": False})
    assert pipeline.process_track("lea", None, "titan") == "quarantine"
    assert files() == []
    pid, info = next(iter(pending.load_pending().items()))
    assert info["user"] == "lea"
    assert [b["data"] for b in said[-1][2]] == [f"pk:{pid}:0", f"pk:{pid}:1", f"no:{pid}"]
    pending.pick_pending("lea", pid, 1)
    assert files() == ["NOMAD/Titan EP/NOMAD - Titan (Live).mp3"]
    assert pending.load_pending() == {}


def en_attente(flow):
    _, resolves = flow
    resolves({**HIT, "conf": 60, "sure": False})
    assert pipeline.process_track("lea", "NOMAD", "Titan", download_specs=["https://x"]) == "quarantine"
    return next(iter(pending.load_pending()))


def test_lien_pas_sur_valide(flow):
    pid = en_attente(flow)
    assert files() == []
    pending.validate_pending("lea", pid)
    assert files() == ["NOMAD/Titan EP/NOMAD - Titan.mp3"]
    assert pending.load_pending() == {} and list(pending.PENDING_DIR.iterdir()) == []


def test_rangement_impossible_garde_le_morceau(flow, monkeypatch):
    pid = en_attente(flow)
    with monkeypatch.context() as m:
        m.setattr(library, "add", lambda *a: (_ for _ in ()).throw(
            OSError(28, "No space left on device")))
        pending.validate_pending("lea", pid)
    assert "plus de place" in flow[0][-1][1]
    pending.validate_pending("lea", pid)                 # place libérée : ça repart
    assert files() == ["NOMAD/Titan EP/NOMAD - Titan.mp3"]


def test_corrige(flow):
    pid = en_attente(flow)
    flow[1]({**HIT, "title": "Lift Off", "album": None})
    assert pipeline.correct_pending("lea", pid, "NOMAD - Lift Off")
    assert files() == ["NOMAD/Lift Off/NOMAD - Lift Off.mp3"]


def test_abandonne(flow):
    pid = en_attente(flow)
    pending.discard_pending("lea", pid)
    assert files() == [] and list(pending.PENDING_DIR.iterdir()) == []


def test_retire(flow):
    pipeline.process_track("lea", "NOMAD", "Titan")
    rid = history.load_added()[0]["id"]
    done, text = history.do_undo(rid)
    assert done and text.startswith("🗑")
    assert files() == []
    assert (config.TRASH_DIR / "NOMAD/Titan EP/NOMAD - Titan.mp3").exists()
    done, text = history.do_undo(rid)
    assert not done and "Déjà retiré" in text


def test_titres_japonais_ne_se_confondent_pas(monkeypatch):
    history.save_added([{"id": "1", "ts": 9e12, "user": "lea", "artist": "宇多田ヒカル",
                       "title": "桜流し", "path": "x", "undone": False}])
    monkeypatch.setattr(navidrome, "call", lambda *a, **k: {})
    assert owned.already_owned("米津玄師", "感電") is None
    assert owned.already_owned("宇多田ヒカル", "桜流し")


def test_attente_enregistree_sans_reference_circulaire(flow):
    en_attente(flow)
    json.loads(pending.PENDING_FILE.read_text())


def test_correction_jamais_un_sosie(flow):
    """Pas sûr de ce qu'on a trouvé : on écrit ce que la personne a dit."""
    pid = en_attente(flow)
    flow[1]({**HIT, "title": "Selfish", "artist": "Sophie Simmons", "conf": 55, "sure": False})
    assert pipeline.correct_pending("lea", pid, "Ordinary Kid - Selfish Girl")
    assert files() == ["Ordinary Kid/Selfish Girl/Ordinary Kid - Selfish Girl.mp3"]


def test_correction_du_titre_seul_garde_l_artiste(flow):
    pid = en_attente(flow)
    flow[1]({**HIT, "title": "Autre", "artist": "Autre", "conf": 55, "sure": False})
    assert pipeline.correct_pending("lea", pid, "Titan II")
    assert files() == ["NOMAD/Titan II/NOMAD - Titan II.mp3"]


def full(*_a):
    raise OSError(28, "No space left on device")


def test_un_echec_laisse_les_boutons(flow, monkeypatch):
    pid = en_attente(flow)
    monkeypatch.setattr(library, "add", full)
    pending.validate_pending("lea", pid)
    assert [b["data"] for b in flow[0][-1][2]] == [f"ok:{pid}", f"no:{pid}", f"pk:{pid}:1"]


def test_tout_prendre_garde_ce_qui_a_rate(flow, monkeypatch):
    pid = en_attente(flow)
    store.FEED.data.clear()
    monkeypatch.setattr(batches.pace, "between", lambda: None)
    with monkeypatch.context() as m:
        m.setattr(library, "add", full)
        batches.job_take_all("lea", pid)
    last = store.FEED.items("lea")[-1]
    assert "plus de place" in last["text"]
    assert [b["data"] for b in last["buttons"]] == [f"ok:{pid}", f"no:{pid}", f"pk:{pid}:1"]
    assert Path(pending.load_pending()[pid]["path"]).exists()
    # La seconde version seulement rate : il ne reste qu'elle, à télécharger
    with monkeypatch.context() as m:
        m.setattr(download, "download_audio", full)
        batches.job_take_all("lea", pid)
    assert files() == ["NOMAD/Titan EP/NOMAD - Titan.mp3"]
    assert [b["data"] for b in store.FEED.items("lea")[-1]["buttons"]] == [f"pk:{pid}:0", f"no:{pid}"]
    batches.job_take_all("lea", pid)
    assert files() == ["NOMAD/Titan EP/NOMAD - Titan (Live).mp3", "NOMAD/Titan EP/NOMAD - Titan.mp3"]
    assert pending.load_pending() == {} and not list(pending.PENDING_DIR.iterdir())
