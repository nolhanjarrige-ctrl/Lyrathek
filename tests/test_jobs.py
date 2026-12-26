"""La file : ses travaux sont déclarés, et ceux d'une version précédente sont repris."""
import ast
import json

import texts

from lyra.jobs import store, work
from lyra.server import app  # noqa: F401  (déclare tous les travaux, comme au démarrage)

# queue.json tel que la version 0.4.1 l'écrit : tous les travaux qu'elle savait reprendre
OLD = {"lots": [["lea", "handle_spotify", ["album", "abc"]], ["lea", "job_take_all", ["0a1b2c3d"]],
                ["lea", "job_artist", ["w1", [0, 2]]],
                ["lea", "job_playlist_import", [{"source": "deezer", "id": "1", "url": "https://x"}]],
                ["lea", "job_playlist_sync", ["f1"]], ["lea", "job_playlist_sync", ["f1", True]],
                ["tom", "job_artist_check", ["a1"]], ["tom", "job_discover", []],
                ["admin", "job_fete", ["noel", "2026", True]]],
       "later": [[9e12, "lea", "job_text", ["Zaz - Je veux"]], [9e12, "lea", "job_text", ["Zaz", True]],
                 [9e12, "lea", "job_heard", [{"artist": "Zaz", "title": "Je veux"}]],
                 [9e12, "tom", "job_pick", [{"videoId": "abcdefghijk", "title": "Titan"}]],
                 [9e12, "tom", "job_action", ["ok:1", "w1", "Titan"]],
                 [9e12, "tom", "job_correct", ["1", "Zaz - Je veux", "w1"]],
                 [9e12, "tom", "job_un_jour_disparu", []]]}


def test_reprend_la_file_de_l_ancienne_version(tmp_path, monkeypatch):
    path = tmp_path / "queue.json"
    path.write_text(json.dumps(OLD), encoding="utf-8")
    monkeypatch.setattr(work, "SAVED", store.Store(path))
    todo = work.Work()
    todo.restore()
    assert [[u, f.__name__, a] for u, f, a in todo.lots] == OLD["lots"]
    assert [[t, u, f.__name__, a] for t, (u, f, a) in todo.later] == OLD["later"][:-1]
    user, fn, args = todo.get()[0]                   # sans rien perdre quand il commence
    todo.put(("lea", work.JOBS["job_playlist_sync"], ("f2",)), lot=True)
    assert json.loads(path.read_text())["lots"] == [*OLD["lots"], ["lea", "job_playlist_sync", ["f2"]]]


def test_tout_ce_qui_entre_dans_la_file_est_declare():
    seen = set()
    for path in texts.LYRA.rglob("*.py"):
        for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(n, ast.Call) or path.name == "work.py":
                continue
            called = [n.func.body, n.func.orelse] if isinstance(n.func, ast.IfExp) else [n.func]
            if {getattr(f, "id", None) or getattr(f, "attr", None) for f in called} & {"enqueue", "enqueue_lot"}:
                fn = n.args[1]
                name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "?")
                assert name in work.JOBS, f"{path.name}:{n.lineno} : il manque @job"
                seen.add(name)
    assert len(seen) > 15


def test_fichier_abime_garde_a_cote(tmp_path):
    path = tmp_path / "prefs.json"
    path.write_text('{"lea": {"mode"', encoding="utf-8")
    prefs = store.Store(path)
    assert prefs.data == {}
    prefs.data["tom"] = {}
    prefs.save()
    assert (tmp_path / "prefs.json.abime").read_text(encoding="utf-8") == '{"lea": {"mode"'
