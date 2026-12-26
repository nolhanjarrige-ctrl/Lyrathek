"""Une nuit : quand elle a lieu, ce qu'elle lance, et les playlists de fêtes."""
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from lyra import backup, config
from lyra.jobs import covers, holidays, nightly, playlists_auto, store as store_, user_library, work
from lyra.music import holiday_calendar

MONDAY = datetime(2026, 12, 28, 5, 1)


@pytest.fixture
def todo(stores, monkeypatch):
    w = work.Work()
    monkeypatch.setattr(work, "WORK", w)
    monkeypatch.setattr(backup, "create", lambda: None)
    monkeypatch.setattr(playlists_auto, "auto_playlists", lambda user: None)
    monkeypatch.setattr(holidays, "fete_tick", lambda: None)
    return w


def test_l_heure_des_taches_de_nuit(stores, monkeypatch):
    monkeypatch.setattr(config, "NIGHT_HOUR", 2)
    due = lambda text: nightly.is_due(datetime.fromisoformat(text))
    assert due("2026-03-28T02:00") and not due("2026-03-28T14:00")     # première fois : à l'heure dite
    stores.NIGHT.data["done"] = "2026-03-28"
    assert not due("2026-03-28T02:30")                                 # un redémarrage ne refait rien
    assert not due("2026-03-29T01:59") and due("2026-03-29T03:00")     # l'heure d'été a sauté 2 h
    assert due("2026-03-30T09:00")                                     # serveur éteint la nuit


def discovering(todo):
    return [u for u, fn, _ in todo.lots if fn.__name__ == "job_discover"]


def test_une_nuit(todo, stores):
    stores.FOLLOW.data = {"f": {"user": "lea"}, "g": {"user": "tom", "off": "arrêt demandé"}}
    stores.ARTFOL.data = {"a": {"user": "tom"}}
    stores.DISC.data = {"lea": {"week": "2026-W52", "done": "2026-W52", "items": []}, "tom": {"off": "x"}}
    nightly.run_night(MONDAY)
    assert [(u, fn.__name__, *a) for u, fn, a in todo.lots] == [
        ("lea", "job_playlist_sync", "f"), ("tom", "job_artist_check", "a"), ("lea", "job_discover"), ("", "job_learn_sounds")]
    assert [fn.__name__ for _, fn, _ in todo.short] == ["job_purge_pending"]


def test_les_decouvertes_sont_rattrapees_un_autre_jour(todo, stores):
    stores.DISC.data = {"lea": {"week": "2026-W52", "done": "2026-W52", "items": []},
                        "tom": {"week": "2026-W53", "done": "2026-W53", "items": [{}]}}
    nightly.run_night(MONDAY.replace(day=30))        # rien lundi : le serveur était éteint
    assert discovering(todo) == ["lea"] and todo.short[-1][1].__name__ == "disc_cleanup"


def test_une_panne_n_arrete_pas_la_nuit(todo, stores, monkeypatch):
    def broken(*a):
        raise OSError("panne")
    for module, name in ((backup, "create"), (playlists_auto, "auto_playlists"), (holidays, "fete_tick")):
        monkeypatch.setattr(module, name, broken)
    nightly.run_night(MONDAY)
    assert discovering(todo) == ["lea", "tom"]


def test_la_semaine_et_la_date_suivent_le_fuseau_choisi(monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):                       # dimanche soir en UTC, lundi matin à Tokyo
            return datetime(2026, 12, 27, 20, 0, tzinfo=timezone.utc).astimezone(tz)
    monkeypatch.setattr(config, "timezone", lambda: ZoneInfo("Asia/Tokyo"))
    monkeypatch.setattr(store_, "datetime", Clock)
    assert store_.this_week() == "2026-W53"
    monkeypatch.setattr(holiday_calendar, "datetime", Clock)
    start = {f["key"]: f["start"] for f in holiday_calendar.upcoming()}
    assert start["noel"] == "2026-12-18"             # encore là le 28 (fin le 28)
    monkeypatch.setattr(config, "timezone", lambda: timezone.utc)
    assert store_.this_week() == "2026-W52"


# --- Playlists de fêtes ------------------------------------------------------------------
def test_une_playlist_de_fete_est_retiree_malgre_une_panne(stores, monkeypatch):
    stores.TOKENS.data["admin"] = {"t": "t", "s": "s"}
    st = stores.FETES.data["noel"] = {"tag": "2026", "pid": "P", "owner": "admin", "shown": ["a"]}
    left, deleted = {"P": {}}, []

    def down(*a, **k):
        raise OSError("panne")
    monkeypatch.setattr(user_library, "user_playlists", lambda u: left)
    monkeypatch.setattr(user_library, "user_call", down)
    holidays.fete_tick(date(2027, 1, 20))
    assert st["pid"] == "P"                          # à réessayer
    monkeypatch.setattr(user_library, "user_call", lambda u, e, id: deleted.append((e, id)))
    holidays.fete_tick(date(2027, 1, 21))
    assert deleted == [("deletePlaylist", "P")] and st["pid"] is None
    st["pid"] = "déjà supprimée à la main"
    holidays.fete_tick(date(2027, 1, 22))
    assert len(deleted) == 1 and st["pid"] is None


def test_l_annonce_d_une_fete_parle_la_langue_de_chacun(stores, monkeypatch):
    stores.PREFS.data = {"lea": {"lang": "fr"}, "tom": {"lang": "en"}}
    monkeypatch.setattr(user_library, "lib_songs", lambda u: [])
    monkeypatch.setattr(user_library, "user_playlists", lambda u: {})
    monkeypatch.setattr(user_library, "make_playlist", lambda *a: ("P", "x"))
    monkeypatch.setattr(user_library, "set_playlist", lambda *a: None)
    monkeypatch.setattr(user_library, "user_call", lambda *a, **k: {})
    monkeypatch.setattr(covers, "cover_one", lambda *a, **k: False)
    monkeypatch.setattr(holiday_calendar, "deezer_candidates", lambda *a: [])
    work.run_job(("lea", holidays.job_fete, ("noel", "2026")), True)
    fr, en = (stores.FEED.items(u)[-1]["text"] for u in ("lea", "tom"))
    assert "nouvelle playlist commune" in fr and "nouvelle" not in en and "playlist" in en
