"""Retrouver beaucoup de titres dans une grande bibliothèque : mêmes réponses qu'avant, bien plus vite."""
import random
import time
from difflib import SequenceMatcher

from lyra.music import matching
from lyra.music.matching import base_title, main_artist, norm, versions


def reference(want_artist, want_title, songs, floor=0.86):
    """La comparaison morceau par morceau de la version 0.4.1, lente mais simple."""
    best, score = None, 0.0
    for s in songs:
        bt, st = base_title(want_title), base_title(s.get("title"))
        if not bt or not st or versions(want_title) != versions(s.get("title")):
            continue
        ts = 1.0 if bt == st else SequenceMatcher(None, bt, st).ratio()
        wa, sa = main_artist(want_artist), norm(s.get("artist"))
        if not wa:
            sc = ts * 0.9
        else:
            asc = 1.0 if wa in sa or sa in wa else SequenceMatcher(None, wa, main_artist(s.get("artist"))).ratio()
            sc = ts * (0.55 + 0.45 * asc) if asc >= 0.6 else 0.0
        if sc > score:
            best, score = s, sc
    return best if score >= floor else None


def test_memes_reponses_que_la_comparaison_complete():
    r = random.Random(4)
    words = ["love", "loves", "lover", "paris", "pariss", "nuit", "nuits", "soleil", "je", "veux", "tonight"]
    ends = ["", "", "", " (Live)", " - Remix", " (feat. Zaz)", " (Official Video)", " - 2011 Remaster"]
    people = ["Zaz", "Zazz", "Stromae", "Stromaé & Lorde", "Stromae, Lorde", "Lorde", "Lordes", "A x B", "", None]

    def one():
        return " ".join(r.choices(words, k=r.randint(1, 3))) + r.choice(ends), r.choice(people)
    songs = [{"id": str(i), "title": t, "artist": a} for i, (t, a) in enumerate(one() for _ in range(150))]
    songs.append({"id": "sans titre"})
    library, found = matching.Library(songs), 0
    for _ in range(300):
        title, artist = one()
        want = reference(artist, title, songs)
        assert matching.best_match(artist, title, library) == want, (artist, title)
        found += bool(want)
    assert 50 < found < 300
    assert matching.best_match("Zaz", "", songs) is None and matching.best_match("Zaz", "x", None) is None


def test_beaucoup_de_titres_absents_restent_rapides():
    r = random.Random(1)
    name = lambda: " ".join("".join(r.choices("abcdefghijklmnopqrstuvwxyz", k=r.randint(4, 9))) for _ in range(2))
    library = matching.Library([{"id": str(i), "title": name(), "artist": name()} for i in range(5000)])
    start = time.process_time()
    for _ in range(20):
        matching.best_match(name(), name(), library)
    assert time.process_time() - start < 3           # 6 s et plus avant
