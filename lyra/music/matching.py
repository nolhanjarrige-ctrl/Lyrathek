"""Retrouver un titre dans la bibliothèque, malgré les petites différences d'écriture."""
import re
import unicodedata
from difflib import SequenceMatcher


def track_key(a, t):
    return f"{norm(a)}|{base_title(t)}"


_NOISE = re.compile(
    r"\s*[\(\[][^\)\]]*\b(feat|ft|with|avec|official|video|audio|lyrics?|clip|remaster(ed)?|"
    r"version|edit|radio|explicit|visuali[sz]er)\b[^\)\]]*[\)\]]"
    r"|\s+-\s+(\d{4}\s+)?remaster(ed)?.*$|\s+-\s+radio edit$|\s+(feat|ft)\.?\s.*$", re.I)
_KEEP = re.compile(r"\b(remix|live|acoustic|slowed|sped|nightcore|instrumental|cover|mix)\b", re.I)


def norm(s):
    s = unicodedata.normalize("NFKD", (s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^\w]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def base_title(t):
    return norm(_NOISE.sub("", t or ""))


def versions(t):
    return {w.lower() for w in _KEEP.findall(t or "")}


def main_artist(a):
    return norm(re.split(r"\s*(?:,|&| feat\.? | ft\.? | x | et | and )\s*", a or "", maxsplit=1)[0])


class Library:
    """Des morceaux préparés pour y chercher beaucoup de titres : les noms ne sont nettoyés
    qu'une fois, et seuls les morceaux d'un artiste ressemblant sont comparés."""
    def __init__(self, songs):
        self.by_id = {s["id"]: s for s in songs or []}
        self._titles, self._artists = {}, {}     # titre / artiste nettoyé -> [(rang, morceau, titre, versions)]
        for rank, s in enumerate(songs or []):
            title = base_title(s.get("title"))
            if title:
                row = rank, s, title, versions(s.get("title"))
                artist = norm(s.get("artist")), main_artist(s.get("artist"))
                self._titles.setdefault(title, []).append((artist, row))
                self._artists.setdefault(artist, []).append(row)

    def best(self, want_artist, want_title, floor):
        artist, title, kinds = main_artist(want_artist), base_title(want_title), versions(want_title)
        if not title:
            return None
        for other, (_rank, s, _title, k) in self._titles.get(title, ()):
            if k == kinds and _same_artist(artist, other) == 1.0:
                return s                         # on ne fera pas mieux
        found = []
        quick = SequenceMatcher(None, "", artist)
        for other, rows in self._artists.items():
            quick.set_seq1(other[1])             # jamais moins que ratio(), et bien plus rapide
            if (artist and artist not in other[0] and other[0] not in artist
                    and (quick.real_quick_ratio() < 0.6 or quick.quick_ratio() < 0.6)):
                continue
            asc = _same_artist(artist, other)
            if asc < 0.6:
                continue
            share = 0.55 + 0.45 * asc if artist else 0.9
            for rank, s, t, k in rows:
                # remix ≠ original, live ≠ studio ; puis des longueurs trop différentes
                if k != kinds or share * 2 * min(len(title), len(t)) / (len(title) + len(t)) < floor:
                    continue
                score = share * SequenceMatcher(None, title, t).ratio()
                if score >= floor:
                    found.append((-score, rank, s))
        return min(found, key=lambda x: x[:2])[2] if found else None


def _same_artist(want, other):
    """0..1 : ressemblance entre l'artiste voulu et (artiste, artiste principal) d'un morceau."""
    full, main = other
    if not want or want in full or full in want:
        return 1.0
    return SequenceMatcher(None, want, main).ratio()


def best_match(want_artist, want_title, songs, floor=0.86):
    """Le morceau de `songs` (une liste, ou une Library pour y chercher plusieurs fois) qui
    ressemble le plus à ce titre, ou None."""
    return (songs if isinstance(songs, Library) else Library(songs)).best(want_artist, want_title, floor)
