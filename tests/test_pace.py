import json

import pytest

from lyra import config
from lyra.jobs import store, work
from lyra.music import filing, pace


@pytest.fixture
def clock(monkeypatch):
    """Une horloge qu'on avance à la main ; les attentes d'un lot la font avancer."""
    now = {"t": 1_000_000.0, "waits": []}
    monkeypatch.setattr(pace.time, "time", lambda: now["t"])

    def idle(until, pause):
        now["waits"].append((until - now["t"], pause))
        now["t"] = until
    monkeypatch.setitem(pace._IDLE, "fn", idle)
    pace._LOT.update(since=0, next=10, last=0.0, gap=False)
    return now


def test_rien_sans_accord(monkeypatch):
    monkeypatch.setattr(config, "DOWNLOADS", False)
    with pytest.raises(pace.Off):
        pace.take("lea")
    with pytest.raises(pace.Off):
        filing.fetch_candidate("lea", {"artist": "A", "title": "B"})


def test_20_par_heure_et_par_compte(clock):
    for _ in range(20):
        pace.take("lea")
        clock["t"] += 60
    with pytest.raises(pace.Later) as e:
        pace.take("lea")
    assert e.value.until == 1_000_000 + 3600
    pace.take("tom")                             # un autre compte n'est pas bloqué
    clock["t"] = e.value.until + 1
    pace.take("lea")


def test_100_par_heure_en_tout(clock):
    for k in range(100):
        pace.take(f"compte{k % 10}")
    with pytest.raises(pace.Later):
        pace.take("nouveau")
    with pace.batch():
        pace.take("nouveau")                     # un lot attend au lieu d'échouer
    assert clock["waits"] == [(3600, True)]


def test_pauses_d_un_lot(clock):
    with pace.batch():
        for _ in range(45):
            pace.between()
            pace.take("lea")
        pace.between()
        n = len(clock["waits"])
        pace.between()                           # rien téléchargé depuis : pas d'attente
        assert len(clock["waits"]) == n
    pauses = [w for w, long in clock["waits"] if long]
    gaps = [w for w, long in clock["waits"] if not long]
    assert len(pauses) >= 2 and all(300 <= w <= 900 for w in pauses)
    assert all(3 <= w <= 9 for w in gaps)


@pytest.fixture
def todo(monkeypatch):
    w = work.Work()
    monkeypatch.setattr(work, "WORK", w)
    store.SAVED.data = {}
    monkeypatch.setattr(pace, "GAP", (0.01, 0.02))
    pace._LOT.update(since=0, next=1000, last=0.0, gap=False)
    return w


def test_un_morceau_seul_passe_devant_un_lot(todo):
    order = []

    def lot(user):
        for k in range(3):
            pace.between()
            pace.take(user)
            order.append(f"lot{k}")
            if k == 0:
                work.enqueue("tom", single)

    def single(user):
        pace.take(user)
        order.append("seul")
        assert work.STATE["current"] == "tom" and not pace._BATCH.get()

    work.enqueue_lot("lea", lot)
    work.run_job(*todo.get())
    assert order == ["lot0", "seul", "lot1", "lot2"]
    assert work.STATE["current"] is None and not todo.waiting()


def job_text(user, text):
    pace.take(user)


def test_limite_atteinte_la_demande_est_gardee(todo, monkeypatch):
    monkeypatch.setattr(config, "HOURLY_USER", 1)
    pace.take("lea")
    work.enqueue("lea", job_text, "x")
    work.run_job(*todo.get())
    assert "ta demande est gardée" in store.FEED.items("lea")[-1]["text"]
    assert todo.waiting("lea") == 1 and todo.get(until=0) is None
    saved = json.loads(store.SAVED.path.read_text())   # et survit à un redémarrage
    other = work.Work()
    store.SAVED.data = saved
    other.restore({"job_text": job_text})
    assert other.later[0][1] == ("lea", job_text, ["x"])


def test_lot_repris_apres_un_redemarrage(todo):
    work.enqueue_lot("lea", job_text, "gros")
    job, lot = todo.get()
    assert lot and store.SAVED.data["lots"] == [["lea", "job_text", ["gros"]]]
    todo.finished(job)
    assert store.SAVED.data["lots"] == []
