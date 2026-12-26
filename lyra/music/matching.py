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
    return norm(re.split(r"\s*(?:,|&| feat\.? | ft\.? | x | et | and )\s*", a or "", 1)[0])


def match_score(want_artist, want_title, song):
    """0..1 : ressemblance entre un titre voulu et un morceau Navidrome."""
    bt, st = base_title(want_title), base_title(song.get("title"))
    if not bt or not st:
        return 0.0
    if versions(want_title) != versions(song.get("title")):
        return 0.0                       # remix ≠ original, live ≠ studio…
    ts = 1.0 if bt == st else SequenceMatcher(None, bt, st).ratio()
    wa, sa = main_artist(want_artist), norm(song.get("artist"))
    if not wa:
        return ts * 0.9
    if wa in sa or sa in wa:
        asc = 1.0
    else:
        asc = SequenceMatcher(None, wa, main_artist(song.get("artist"))).ratio()
    return ts * (0.55 + 0.45 * asc) if asc >= 0.6 else 0.0


def best_match(want_artist, want_title, songs, floor=0.86):
    best, score = None, 0.0
    for s in songs or []:
        sc = match_score(want_artist, want_title, s)
        if sc > score:
            best, score = s, sc
    return best if score >= floor else None
