"""Retrouver la version exacte d'un extrait en comparant les sons (same_sound.py, versions.py)."""
import array
import json
import math
import random
import subprocess
import wave

import pytest

from lyra import config
from lyra.jobs import requests, store
from lyra.music import clips, download, notify, pending, pipeline, same_sound, shazam_id, sources, versions
from lyra.server import feed_api

pytestmark = pytest.mark.skipif(not same_sound.available(), reason="ffmpeg sans chromaprint")


@pytest.fixture(scope="session")
def songs(tmp_path_factory):
    """Trois « morceaux » différents de 40 s, et des versions du premier."""
    folder = tmp_path_factory.mktemp("sons")
    for name, seed in (("a", 1), ("b", 2), ("c", 3)):
        rnd, rate, out = random.Random(seed), 11025, array.array("h")
        while len(out) < 40 * rate:
            notes = [220 * 2 ** (rnd.randrange(24) / 12) for _ in range(3)]
            n = int(rate * rnd.choice((0.2, 0.3, 0.4)))
            out.extend(int(sum(6000 * math.exp(-4 * i / n) * math.sin(2 * math.pi * f * i / rate) for f in notes))
                       for i in range(n))
        with wave.open(str(folder / f"{name}.wav"), "wb") as w:
            w.setparams((1, 2, rate, 0, "NONE", ""))
            w.writeframes(out.tobytes())

    def make(name, *args, src="a.wav"):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(folder / src), *args, str(folder / name)], check=True)
    make("slowed.mp3", "-af", "aresample=44100,asetrate=37485,aresample=44100")
    make("extrait.mp3", "-ss", "8.3", "-t", "15", "-b:a", "64k", src="slowed.mp3")
    make("silence.wav", "-af", "volume=0", "-t", "15")
    return folder


def test_la_version_et_sa_vitesse(songs):
    clip = same_sound.Clip(songs / "extrait.mp3")
    compare = {n: clip.compare(same_sound.fingerprint(songs / n)) for n in ("slowed.mp3", "a.wav", "b.wav", "c.wav")}
    error, speed = compare["slowed.mp3"]
    assert error < 0.15 and speed == 1.0
    error, speed = compare["a.wav"]
    assert error <= same_sound.RELATED and abs(speed - 0.85) < 0.03       # le même, joué plus vite
    assert min(compare["b.wav"][0], compare["c.wav"][0]) > same_sound.RELATED + 0.02


def test_un_silence_ne_ressemble_a_rien(songs, tmp_path):
    assert same_sound.Clip(songs / "silence.wav").ways == []
    (tmp_path / "vide.mp3").write_bytes(b"")
    assert same_sound.Clip(tmp_path / "vide.mp3").ways == [] and same_sound.fingerprint(tmp_path / "vide.mp3") == b""


@pytest.fixture
def web(songs, monkeypatch):
    """web({recherche: [morceaux]}) : ce que YouTube et SoundCloud répondraient."""
    asked = []

    def answer(results):
        def search(query):
            asked.append(query)
            return [{"artist": "DJ", "title": n, "album": None, "cover": None, "videoId": n, "seconds": 40}
                    for n in results.get(query, [])]
        monkeypatch.setattr(versions, "_youtube", search)
        monkeypatch.setattr(versions, "_soundcloud", lambda query: [])
        monkeypatch.setattr(versions, "_sound", lambda c, folder: songs / c["videoId"])
        return asked
    return answer


def test_trouve_la_version_ralentie(songs, web):
    asked = web({"montagem": ["b.wav", "a.wav", "c.wav"], "DJ a.wav slowed reverb": ["b.wav", "slowed.mp3"]})
    found = versions.find(songs / "extrait.mp3", ["montagem"])
    assert found.same["title"] == "slowed.mp3" and "seconds" not in found.same
    assert asked == ["montagem", "DJ a.wav slowed reverb"]


def test_sinon_propose_les_plus_proches(songs, web, monkeypatch):
    web({"montagem": ["b.wav", "a.wav", "manque.wav"]})
    found = versions.find(songs / "extrait.mp3", ["montagem"])
    assert found.same is None and [c["title"] for c in found.close] == ["a.wav", "b.wav"]
    monkeypatch.setattr(config, "COMPARE", False)
    assert versions.find(songs / "extrait.mp3", ["montagem"]) == versions.Found()


def test_s_arrete_quand_la_source_refuse(songs, web, monkeypatch):
    tries = []
    web({"x": [f"{k}.wav" for k in range(4)], "y": ["a.wav"]})
    monkeypatch.setattr(versions, "_sound", lambda c, folder: tries.append(c) or 1 / 0)
    assert versions.find(songs / "extrait.mp3", ["x", "y"]) == versions.Found() and len(tries) == versions.GIVE_UP


def test_resultats_de_soundcloud(monkeypatch):
    rows = [{"title": "DJ Zed - Montagem (Slowed)", "uploader": "Zed Records", "duration": 95.2,
             "webpage_url": "https://soundcloud.com/zed/m", "thumbnails": [{"url": "https://i/1"}]},
            {"title": "Mix d'une heure", "url": "https://soundcloud.com/zed/mix", "duration": 3600},
            {"title": None, "url": "https://soundcloud.com/zed/vide"}]
    monkeypatch.setattr(download, "run", lambda cmd, timeout: subprocess.CompletedProcess(
        cmd, 0, json.dumps({"entries": rows}), ""))
    monkeypatch.setattr(versions, "ytm", lambda: None)
    [c] = versions._candidates("montagem")
    assert (c["artist"], c["title"], c["url"]) == ("DJ Zed", "Montagem (Slowed)", "https://soundcloud.com/zed/m")


@pytest.mark.parametrize("info, page, want", [
    ({"track": "original sound - dj_zed", "artist": "dj_zed", "description": "olha isso #funk #fyp"}, None,
     ["dj_zed funk", "olha isso funk"]),
    ({"description": "#fyp"}, {"title": "som original", "artist": "DJ Zed"}, ["DJ Zed remix"]),
    ({"track": "Montagem Xonada", "artist": "DJ Zed", "uploader": "lea"}, None, ["DJ Zed Montagem Xonada"]),
    ({}, None, [])])
def test_ce_qu_on_cherche_pour_un_extrait(info, page, want):
    assert clips.clip_searches(info, page) == want


def test_les_mots_de_la_personne():
    assert versions.from_words(" bum bum  tam tam funk ") == ["bum bum tam tam funk"]
    assert versions.from_words("dj zed") == ["dj zed", "dj zed remix", "dj zed funk"]


@pytest.fixture
def clip_site(songs, monkeypatch):
    """Un TikTok dont Shazam ne connaît pas le son, et que la page n'explique pas."""
    monkeypatch.setattr(config, "DOWNLOADS", True)
    monkeypatch.setattr(config, "SHAZAM_FIRST", True)
    monkeypatch.setattr(sources.webpage, "check_public", lambda url: None)
    monkeypatch.setattr(download, "ytdlp_once", lambda url, folder: songs / "extrait.mp3")
    monkeypatch.setattr(shazam_id, "recognize_file", lambda path: None)
    monkeypatch.setattr(clips, "resolve_url", lambda url: url)
    monkeypatch.setattr(clips, "tiktok_page_music", lambda url: None)
    monkeypatch.setattr(clips, "clip_info", lambda url: {})
    monkeypatch.setattr(requests.artists, "offer_artist", lambda user, text: False)
    said = []
    monkeypatch.setattr(notify, "send", lambda user, text, buttons=None: said.append((text, buttons)))
    return said


URL = "https://www.tiktok.com/@x/video/1"


def test_un_son_inconnu_puis_un_indice(clip_site, web, monkeypatch):
    web({"montagem funk": ["b.wav", "slowed.mp3"]})
    requests.job_text("lea", URL)
    [(text, buttons)] = clip_site
    assert text.startswith("🤷") and [b["data"][:3] for b in buttons] == ["no:"]
    [(pid, info)] = pending.load_pending().items()
    kept = info["sound"]
    done = []
    monkeypatch.setattr(pipeline, "process_track", lambda *a, **k: done.append((a, k["trusted"])))
    assert pipeline.correct_pending("lea", pid, "montagem funk")
    [(args, trusted)] = done
    assert args == ("lea", "DJ", "slowed.mp3") and trusted["exact"] and trusted["videoId"] == "slowed.mp3"
    assert pending.load_pending() == {} and not pending.Path(kept).exists()


def test_un_indice_qui_ne_suffit_pas_garde_le_son(clip_site, web):
    web({"zed remix": ["b.wav"]})
    requests.job_text("lea", URL)
    [pid] = pending.load_pending()
    pipeline.correct_pending("lea", pid, "zed remix")
    [(new, info)] = pending.load_pending().items()
    assert new != pid and pending.Path(info["sound"]).exists() and info["candidates"][0]["title"] == "b.wav"
    assert [b["data"].split(":")[0] for b in clip_site[-1][1]] == ["pk", "no"]
    pending.drop_pending(new)


def test_accelere_reconnu_par_shazam_on_prend_la_bonne_version(clip_site, web, monkeypatch):
    hit = {"artist": "DJ", "title": "Montagem", "speed": 0.85, "clean": None, "sure": True}
    monkeypatch.setattr(shazam_id, "recognize_file", lambda path: dict(hit))
    web({"DJ Montagem slowed reverb": ["slowed.mp3"]})
    assert sources.seed_from_spec(URL, print)[4]["exact"]
    web({})                                      # la version n'est nulle part : l'original, comme avant
    assert sources.seed_from_spec(URL, print)[:2] == ("DJ", "Montagem")


def test_on_telecharge_ce_son_la_et_pas_un_autre(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DOWNLOADS", True)
    seen = []
    monkeypatch.setattr(pipeline.identify, "resolve_metadata", None)
    monkeypatch.setattr(pipeline.owned, "already_owned", lambda *a: None)
    monkeypatch.setattr(pipeline.pace, "take", lambda user: None)
    monkeypatch.setattr(pipeline.download, "download_audio", lambda specs, tmp: seen.append(specs) or tmp_path / "x.mp3")
    monkeypatch.setattr(pipeline.tags, "finalize", lambda *a: None)
    monkeypatch.setattr(pipeline.filing, "store", lambda *a: True)
    c = {"artist": "DJ", "title": "M (Slowed)", "album": None, "cover": None, "videoId": None, "exact": True}
    assert pipeline.process_track("lea", "DJ", "M (Slowed)", trusted={**c, "url": "https://soundcloud.com/z/m"}) == "ok"
    assert pipeline.process_track("lea", "DJ", "M (Slowed)", trusted={**c, "videoId": "abc"}) == "ok"
    assert seen == [["https://soundcloud.com/z/m"], ["https://music.youtube.com/watch?v=abc"]]


def test_le_fil_dit_qu_on_attend_un_indice():
    notify.set_notifier(store.FEED.add)
    pending.ask_hint("ana", None)
    pending.ask_hint("ana", "/x/son.mp3", [{"artist": "DJ", "title": "M", "url": "https://soundcloud.com/z/m"}])
    plain, near = [i for i in feed_api.feed_view("ana") if i["pid"]][-2:]
    assert not plain["hint"] and near["hint"] and near["choice"]
    assert near["buttons"][0]["cand"]["link"] == "https://soundcloud.com/z/m"
