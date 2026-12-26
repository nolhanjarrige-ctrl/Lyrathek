"""
Recherche croisée artiste + titre sur YouTube Music.

Problème : « Selfish girl ordinary kid » → le 1er résultat YT Music est
« Sophie Simmons — Selfish » parce qu'Ordinary Kid est un petit artiste.

Principe :
  1. On découpe la requête à chaque frontière de mot  -> couples (titre, artiste)
     dans les deux sens. Syntaxe explicite acceptée : « titre - artiste »,
     « titre / artiste », « artiste : titre ».
  2. En PARALLÈLE :
       - recherche "songs" sur la requête complète
       - recherche "artists" sur chaque morceau de requête  -> artistes réels
  3. Pour chaque artiste trouvé dont le nom colle à un bout de la requête,
     2e vague parallèle : recherche "songs" sur « <reste> <artiste> »
     et sur « <artiste> » seul (catalogue de l'artiste).
  4. On croise : chaque morceau candidat est noté
        score = 0.55 * sim(titre, partie titre) + 0.45 * sim(artiste, partie artiste)
     sur le meilleur découpage. Un morceau dont l'artiste ne correspond à
     aucun bout de la requête est fortement pénalisé.
  5. Retour : (meilleur, alternatives, confiant)
       confiant=False  -> on propose des boutons au lieu de télécharger.
"""
from __future__ import annotations

import re
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from difflib import SequenceMatcher

try:
    from ytmusicapi import YTMusic
except ImportError:  # permet les tests hors ligne
    YTMusic = None

CONFIDENT_SCORE = 0.80   # au-dessus : téléchargement direct
MAX_WORDS_SPLIT = 10     # au-delà, on ne teste pas tous les découpages
EXPLICIT_SEP = re.compile(r"\s+[-–—/|]\s+|\s*:\s+")

_local = threading.local()
_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="recherche")   # gardé : ses clients aussi

# Accents latins, points des voyelles arabes et hébraïques : on écrit souvent sans
_MARKS = re.compile("[\u0300-\u036f\u0591-\u05c7\u064b-\u065f\u0670]")


def _yt():
    """Une instance YTMusic par thread (la session requests n'est pas thread-safe)."""
    if not hasattr(_local, "yt"):
        _local.yt = YTMusic()
    return _local.yt


# ---------------------------------------------------------------- texte
def norm(s: str) -> str:
    # sans accents, mais en gardant les autres écritures (japonais, cyrillique…)
    s = unicodedata.normalize("NFKD", (s or "").lower())
    raw = s = unicodedata.normalize("NFC", _MARKS.sub("", s))
    s = re.sub(r"\((feat|ft|with|prod)[^)]*\)|\[[^\]]*\]", " ", s)
    s = re.sub(r"\b(feat|ft)\.?\s.*$", " ", s)
    s = re.sub(r"\b(official|video|audio|lyrics?|clip|hd|mv)\b", " ", s)
    s = "".join(c if _in_word(c) else " " for c in s)
    # « Video » ou « !!! » sont aussi de vrais noms : jamais réduits à rien
    return " ".join(s.split()) or " ".join(raw.split())


def _in_word(c):
    """Lettre, chiffre, ou signe qui fait partie du mot (voyelles du hindi, du thaï…)."""
    return c.isalnum() or (unicodedata.category(c) in ("Mn", "Mc") and not "\ufe00" <= c <= "\ufe0f")


def main_artist(artist: str) -> str:
    """Le premier nom d'une liste d'artistes, normalisé."""
    return norm(re.split(r"\s*(?:,|&| feat\.? | ft\.? | x )\s*", artist or "")[0])


def by_artist(want: str, artist: str) -> bool:
    """`want` (déjà normalisé) est-il un des noms de `artist` ? En mots entiers :
    « Air » n'est pas « Fairuz ». Vide = n'importe lequel."""
    return not want or f" {want} " in f" {norm(artist)} "


def artist_sim(a: str, b: str) -> float:
    """Stricte : pas de bonus « mots en commun » (« girl » ≠ « SCOTLAND GIRL »)."""
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    return 1.0 if a == b else SequenceMatcher(None, a, b).ratio()


ARTIST_MIN = 0.80   # en dessous, le découpage « titre + artiste » ne compte pas


def sim(a: str, b: str) -> float:
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ratio = SequenceMatcher(None, a, b).ratio()
    # bonus si tous les mots de l'un sont dans l'autre ("selfish" vs "selfish girl" non)
    ta, tb = set(a.split()), set(b.split())
    jacc = len(ta & tb) / len(ta | tb)
    return max(ratio, jacc)


# ---------------------------------------------------------------- découpage
def splits(query: str) -> list[tuple[str, str]]:
    """Couples (titre, artiste) plausibles."""
    m = EXPLICIT_SEP.split(query.strip(), maxsplit=1)
    if len(m) == 2:
        a, b = m[0].strip(), m[1].strip()
        if ":" in query and not re.search(r"\s[-–—/|]\s", query):
            return [(b, a)]            # « artiste : titre »
        return [(a, b), (b, a)]        # « titre - artiste » (ou l'inverse)

    words = query.split()
    out = [(query, "")]                # titre seul, artiste inconnu
    if 2 <= len(words) <= MAX_WORDS_SPLIT:
        for i in range(1, len(words)):
            left, right = " ".join(words[:i]), " ".join(words[i:])
            out.append((left, right))  # titre artiste
            out.append((right, left))  # artiste titre
    return out


# ---------------------------------------------------------------- résultats
@dataclass
class Track:
    video_id: str
    title: str
    artists: str
    album: str = ""
    score: float = 0.0
    cover: str = ""


def _to_track(r: dict) -> Track | None:
    vid = r.get("videoId")
    if not vid:
        return None
    artists = ", ".join(a.get("name", "") for a in (r.get("artists") or []))
    album = (r.get("album") or {}).get("name", "") if isinstance(r.get("album"), dict) else ""
    thumbs = r.get("thumbnails") or []
    cover = thumbs[-1].get("url", "") if thumbs else ""
    return Track(vid, r.get("title", ""), artists, album, 0.0, cover)


def _search(q: str, flt: str, limit: int = 20) -> list[dict]:
    try:
        return _yt().search(q, filter=flt, limit=limit) or []
    except Exception:
        return []


def score_track(t: Track, cands: list[tuple[str, str]]) -> float:
    best = 0.0
    for title_part, artist_part in cands:
        s_title = sim(t.title, title_part)
        if artist_part:
            names = [t.artists] + t.artists.split(", ") if t.artists else []
            s_art = max((artist_sim(a, artist_part) for a in names), default=0)
            if s_art < ARTIST_MIN:   # ce bout de requête n'est pas cet artiste
                continue
            s = 0.55 * s_title + 0.45 * s_art
        else:
            s = 0.75 * s_title       # pas d'info artiste : jamais "confiant" seul
        best = max(best, s)
    return round(best, 3)


# ---------------------------------------------------------------- API
def find_track(query: str, n_alts: int = 3,
               pairs: list[tuple[str, str]] | None = None
               ) -> tuple[Track | None, list[Track], bool]:
    """pairs : couples (titre, artiste) déjà connus -> pas de découpage de la
    requête (utile quand le titre contient lui-même « - »)."""
    cands = pairs or splits(query)
    parts = sorted({p for c in cands for p in c if p})

    # Vague 1 : morceaux (requête complète) + artistes (chaque bout) en parallèle
    f_songs = _POOL.submit(_search, query, "songs", 20)
    f_arts = {p: _POOL.submit(_search, p, "artists", 5) for p in parts}
    song_results = f_songs.result()
    artist_hits: dict[str, tuple[str, float]] = {}   # nom -> (bout de requête, sim)
    for part, fut in f_arts.items():
        for a in fut.result():
            name = a.get("artist") or a.get("title") or ""
            s = artist_sim(name, part)
            if s >= 0.85 and s > artist_hits.get(name, ("", 0))[1]:
                artist_hits[name] = (part, s)

    # Vague 2 : pour chaque artiste confirmé, son catalogue + « reste + artiste »
    extra_queries = set()
    for name, (part, _) in artist_hits.items():
        rest = norm(query).replace(norm(part), " ").strip()
        extra_queries.add(name)
        if rest:
            extra_queries.add(f"{rest} {name}")
    extra = [r for fut in [_POOL.submit(_search, q, "songs", 20) for q in extra_queries]
             for r in fut.result()]

    # Croisement
    seen: dict[str, Track] = {}
    for r in song_results + extra:
        t = _to_track(r)
        if t and t.video_id not in seen:
            t.score = score_track(t, cands)
            # bonus si l'artiste a été confirmé par la recherche "artists"
            if any(artist_sim(a, n) >= 0.9 for a in t.artists.split(", ") for n in artist_hits):
                t.score = round(min(1.0, t.score + 0.05), 3)
            seen[t.video_id] = t

    ranked = sorted(seen.values(), key=lambda t: t.score, reverse=True)
    if not ranked:
        return None, [], False
    best = ranked[0]
    margin = best.score - (ranked[1].score if len(ranked) > 1 else 0)
    confident = best.score >= CONFIDENT_SCORE and margin >= 0.05
    return best, ranked[1:1 + n_alts], confident
