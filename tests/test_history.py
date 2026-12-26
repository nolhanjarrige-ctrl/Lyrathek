"""Les fichiers added.json et pending.json : modifiés par plusieurs fils, jamais perdus."""
import threading

import pytest

from lyra.music import history, pending


def test_rien_ne_se_perd_entre_deux_fils():
    """Un compte supprimé depuis le site pendant que la file range des morceaux."""
    history.save_added([{"id": "x", "ts": 1, "user": "parti", "path": "p"}] * 500)

    def add():
        for i in range(20):
            history.record_added("lea", {"title": str(i)}, "p")
    threads = [threading.Thread(target=add), threading.Thread(target=add),
               *(threading.Thread(target=pending.forget_user, args=("parti",)) for _ in range(20))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    got = history.load_added()
    assert sum(e["user"] == "lea" for e in got) == 40
    assert not any(e["user"] == "parti" for e in got) and len(got) == 540


def test_un_fichier_abime_est_garde():
    history.record_added("lea", {"title": "a"}, "p")
    broken = history.ADDED_FILE.read_text()[:-5]
    history.ADDED_FILE.write_text(broken)
    history.record_added("lea", {"title": "b"}, "p")
    assert [e["title"] for e in history.load_added()] == ["b"]
    assert history.ADDED_FILE.with_name("added.json.abime").read_text() == broken


def test_une_panne_de_lecture_n_efface_rien(monkeypatch):
    history.record_added("lea", {"title": "a"}, "p")
    with monkeypatch.context() as m:
        m.setattr(type(history.ADDED_FILE), "read_text", lambda *a, **k: (_ for _ in ()).throw(OSError(24, "Trop")))
        history.record_added("lea", {"title": "b"}, "p")
    assert [e["title"] for e in history.load_added()] == ["a"]


def test_fiche_partie_pendant_une_correction():
    pending.set_meta("parti", {"title": "x"})
    assert pending.load_pending() == {}


@pytest.mark.parametrize("days", ["0", "-1", "99999999"])
def test_invitation_sans_duree_absurde(days, capsys):
    from lyra import invites
    with pytest.raises(SystemExit):
        invites.main(["new", "--expires", days])
    assert "3650" in capsys.readouterr().err
