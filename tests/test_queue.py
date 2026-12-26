"""La file : rien ne se perd à un redémarrage, et rien ne noie le fil de messages."""
import json

import pytest

from lyra.jobs import artists, batches, requests, work
from lyra.music import filing, history, pace
from lyra.server import feed_api


@pytest.fixture
def todo(stores, monkeypatch):
    w = work.Work()
    monkeypatch.setattr(work, "WORK", w)
    return w


def restarted(stores):
    """La file après un arrêt brutal : seul le disque est resté."""
    stores.SAVED.data = json.loads(stores.SAVED.path.read_text(encoding="utf-8"))
    w = work.Work()
    w.restore()
    return w


def names(jobs):
    return [(u, f.__name__, *a) for u, f, a in jobs]


def test_les_demandes_courtes_survivent(todo, stores):
    work.enqueue("lea", requests.job_text, "un")
    work.enqueue("tom", requests.job_text, "deux")
    todo.get()                                       # « un » est en cours quand tout s'arrête
    assert names(restarted(stores).short) == [("lea", "job_text", "un"), ("tom", "job_text", "deux")]


def test_une_demande_remise_a_plus_tard_n_est_ni_perdue_ni_refaite(todo, stores):
    for word in ("un", "deux"):
        todo.postpone(("lea", requests.job_text, (word,)), 0)          # l'heure est venue pour les deux
    work.enqueue_lot("tom", batches.job_take_all, "x")
    job = todo.get()[0]
    assert names(restarted(stores).short) == [("lea", "job_text", "un"), ("lea", "job_text", "deux")]
    todo.finished(job)
    assert names(restarted(stores).short) == [("lea", "job_text", "deux")]
    todo.finished(todo.get()[0])
    assert not restarted(stores).short and not restarted(stores).later


def test_limite_atteinte_une_seule_fois_dans_le_fichier(todo, stores, monkeypatch):
    def later(user, text):
        raise pace.Later(9e12, False)
    later.__name__ = "job_text"
    todo.put(("lea", later, ("un",)))
    monkeypatch.setattr(pace, "clock", lambda ts: "12:00")
    work.run_job(*todo.get())
    assert stores.SAVED.data["short"] == [] and len(stores.SAVED.data["later"]) == 1


def test_un_fichier_envoye_est_redemande(todo, stores):
    stores.PREFS.data["tom"] = {"lang": "en"}
    work.enqueue("lea", requests.job_add_file, "/tmp/x.mp3", "x.mp3")
    work.enqueue("lea", requests.job_listen, "/tmp/y.webm")
    work.enqueue("tom", requests.job_listen, "/tmp/z.webm")
    again = restarted(stores)
    assert not again.short
    assert [len(stores.FEED.items(u)) for u in ("lea", "tom")] == [1, 1]
    assert "Renvoie-le" in stores.FEED.items("lea")[0]["text"]
    assert "send it again" in stores.FEED.items("tom")[0]["text"]
    restarted(stores)
    assert len(stores.FEED.items("lea")) == 1        # dit une seule fois


def card(stores, n=30):
    return stores.FEED.add("lea", "Zaz", kind="artist", extra={
        "name": "Zaz", "tracks": [{"videoId": f"v{i}", "title": f"T{i}", "artist": "Zaz"} for i in range(n)]})


def test_les_titres_coches_n_ont_plus_besoin_de_la_carte(todo, stores, monkeypatch):
    got = []
    monkeypatch.setattr(batches, "take_many", lambda user, tracks, label: got.append((label, len(tracks))))
    mid = card(stores)
    tracks = stores.FEED.get("lea", mid)["extra"]["tracks"]
    artists.job_artist("lea", mid, [0, 1])                             # ancienne file, carte présente
    stores.FEED.data["lea"].clear()
    artists.job_artist("lea", mid, [0, 1], {"name": "Zaz", "tracks": tracks[:2]})
    assert got == [("Zaz", 2)] * 2
    stores.FEED.data["lea"].clear()
    artists.job_artist("lea", mid, [0, 1])                             # ancienne file, carte partie
    assert "plus en attente" in stores.FEED.items("lea")[-1]["text"] and len(got) == 2


def test_ouvrir_un_album_sans_la_carte(todo, stores, monkeypatch):
    class Music:
        def get_album(self, _id):
            return {"title": "Paris", "tracks": [{"videoId": "v", "title": "Sous le ciel"}]}
    monkeypatch.setattr(artists, "ytm", Music)
    monkeypatch.setattr(artists, "owned_titles", lambda name: set())
    artists.job_album("lea", "parti", 0, {"title": "Paris", "browseId": "b"}, "Zaz")
    assert stores.FEED.items("lea")[-1]["extra"]["tracks"][0]["artist"] == "Zaz"


def test_une_seule_annonce_de_pause_par_lot(todo, stores, monkeypatch):
    now = {"t": 1_000_000.0}
    monkeypatch.setattr(pace.time, "time", lambda: now["t"])

    def wait(lots=True, until=None):                 # personne d'autre : l'heure passe
        now["t"] = until + 1
    monkeypatch.setattr(todo, "get", wait)
    monkeypatch.setitem(pace._IDLE, "fn", work.lot_wait)
    pace._LOT.update(since=0, next=1000, last=0.0, gap=False)
    pace._DONE.extend((now["t"] - 3000 + 20 * i, "tom", True) for i in range(100))
    stores.FEED.add("lea", "avant")

    def lot(user):
        for _ in range(40):
            pace.between()
            pace.take(user)
    work.run_job(("lea", lot, ()), True)
    assert len(pace._DONE) > 40 and [i["text"][:5] for i in stores.FEED.items("lea")][0] == "avant"
    assert len(stores.FEED.items("lea")) == 2


def test_le_lot_d_un_compte_supprime_s_arrete(todo, stores, monkeypatch):
    monkeypatch.setattr(filing.download, "download_audio", lambda *a: pytest.fail("rien à télécharger"))
    monkeypatch.setattr(batches.owned, "already_owned", lambda *a, **k: None)
    pace._LOT.update(since=0, next=1000, last=0.0, gap=False)
    stores.GONE.data["lea"] = {"ts": 1, "back": False}
    work.run_job(("lea", lambda user: batches.take_many(user, [({"artist": "A", "title": "B"}, None)], "x"), ()), True)
    assert not stores.FEED.items("lea") and not history.load_added()


def test_la_carte_envoie_ses_titres_avec_la_demande(todo, stores):
    from lyra.server import artists_api

    class Site:
        def __init__(self, **body):
            self.body = {"id": mid, **body}

        def json_body(self):
            return self.body

        def send(self, code, data):
            assert code == 200, data
    mid = card(stores, 3)
    stores.FEED.update_extra("lea", mid, lambda ex: ex.update(albums=[{"title": "Paris", "browseId": "b"}]))
    artists_api.card(Site(mode="picks", picks=[0, 2]), "lea")
    artists_api.card(Site(mode="album", k=0), "lea")
    assert [t["title"] for t in todo.lots[0][2][2]["tracks"]] == ["T0", "T2"]
    assert todo.short[0][2][2:] == ({"title": "Paris", "browseId": "b"}, "Zaz")


def test_la_progression_se_voit_et_ne_remplit_pas_le_fil(todo, stores, monkeypatch):
    seen = []
    monkeypatch.setitem(work.STATE, "progress", None)
    monkeypatch.setattr(pace, "between", lambda: seen.append(work.busy_info("lea")["progress"]))
    monkeypatch.setattr(batches.owned, "already_owned", lambda artist, title: {"title": title})

    def job_take_all(user, pid):
        batches.take_many(user, [({"artist": "A", "title": str(k)}, None) for k in range(12)], "Lot")
    work.run_job(("lea", job_take_all, ("x",)), True)
    assert seen[0] == {"label": "Lot", "done": 0, "total": 12} and seen[-1]["done"] == 11
    assert work.busy_info("tom")["progress"] is None and work.STATE["progress"] is None
    assert len(stores.FEED.items("lea")) == 1                       # le bilan seulement


def test_les_etapes_sont_reconnues():
    assert all(map(feed_api.is_step, ("🎧 J'écoute…", "☕ Pause jusqu'à 03:12, pour…", "🕒 En file", "… 5/12 · ✅ 3")))
    assert not any(map(feed_api.is_step, ("✅ Ajouté : A — B\nIl arrive…", "❌ Échec : refusé", "Titre")))
