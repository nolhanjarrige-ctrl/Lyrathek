"""Identifier un morceau et le vérifier sur YouTube Music, iTunes et Deezer : tags propres, pochette, confiance."""
import json
import urllib.parse
import urllib.request

from .. import config
from . import owned, smart_search
from .ytmusic import ytm

try:
    from rapidfuzz import fuzz

    def similarity(a, b):
        return int(fuzz.token_set_ratio((a or "").lower(), (b or "").lower()))
except Exception:
    from difflib import SequenceMatcher

    def similarity(a, b):
        return int(SequenceMatcher(None, (a or "").lower(), (b or "").lower())
                   .ratio() * 100)

ART_MIN = 72
SAME_ARTIST = 70


def _match_score(q_artist, q_title, r_artist, r_title):
    """0..100. Un même titre par un autre artiste reste sous ART_MIN : c'est un sosie."""
    want = f"{q_artist or ''} {q_title or ''}".strip()
    got = f"{r_artist or ''} {r_title or ''}".strip()
    s = similarity(want, got)
    if q_title:
        s = max(s, similarity(q_title, r_title) - 4)
    a, b = smart_search.norm(q_artist), smart_search.norm(r_artist)
    # L'artiste peut n'être nommé que dans le titre (vidéo d'une autre chaîne)
    if a and b and similarity(a, b) < SAME_ARTIST and not smart_search.by_artist(b, q_title):
        s = min(s, ART_MIN - 1)
    return s


def itunes_lookup(artist, title):
    """Renvoie dict {artist,title,album,cover} vérifié ou None."""
    term = f"{artist or ''} {title or ''}".strip()
    if not term:
        return None
    q = urllib.parse.quote(term)
    url = (f"https://itunes.apple.com/search?term={q}"
           f"&media=music&entity=song&limit=5")
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception:
        return None
    best, best_s = None, -1
    for res in data.get("results") or []:
        s = _match_score(artist, title, res.get("artistName"), res.get("trackName"))
        if s > best_s:
            best_s, best = s, res
    if not best or best_s < ART_MIN:
        return None
    art = best.get("artworkUrl100") or best.get("artworkUrl60")
    cover = (art.replace("100x100bb", "600x600bb").replace("60x60bb", "600x600bb")
             if art else None)
    return {"artist": best.get("artistName"), "title": best.get("trackName"),
            "album": best.get("collectionName"), "cover": cover, "score": best_s}


def deezer_lookup(artist, title):
    term = f"{artist or ''} {title or ''}".strip()
    if not term:
        return None
    q = urllib.parse.quote(term)
    url = f"https://api.deezer.com/search?q={q}&limit=5"
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception:
        return None
    best, best_s = None, -1
    for res in data.get("data") or []:
        r_artist = (res.get("artist") or {}).get("name", "")
        s = _match_score(artist, title, r_artist, res.get("title"))
        if s > best_s:
            best_s, best = s, res
    if not best or best_s < ART_MIN:
        return None
    alb = best.get("album") or {}
    cover = alb.get("cover_xl") or alb.get("cover_big") or alb.get("cover")
    return {"artist": (best.get("artist") or {}).get("name"),
            "title": best.get("title"), "album": alb.get("title"),
            "cover": cover, "score": best_s}


# Marqueurs de versions « ce n'est pas le morceau original » : karaoké,
# instrumental, piste sans voix… On les pénalise fortement pour qu'ils ne
# soient JAMAIS choisis en haute confiance — sauf si l'utilisateur les demande.
# (On NE touche pas à remix / slowed / nightcore / sped up : ça, c'est voulu.)
_JUNK_MARK = [
    "karaoke", "カラオケ", "가라오케", "노래방", "instrumental", "no guide",
    "guide melody", "originally performed", "backing track", "minus one",
    "sing along", "lyrics only", "off vocal", "bgm",
]


def _junk_penalty(seed, title, artist):
    """35 points de malus si le candidat est une version « pas l'original »
    (karaoké…) que l'amorce ne demandait pas ; 0 sinon."""
    blob = f"{title} {artist}".lower()
    s = (seed or "").lower()
    for w in _JUNK_MARK:
        if w in blob and w not in s:
            return 35
    return 0


def resolve_metadata(seed_artist, seed_title, direct=False, trusted=False):
    """Cœur du « born correct ». À partir d'une amorce (artiste?, titre), renvoie
    le meilleur candidat {title, artist, album, cover, conf, videoId, candidates}
    OU None. `conf` = 0..100. `candidates` = top 3 (le choisi en tête) pour
    pouvoir proposer d'autres versions à l'utilisateur."""
    seed_q = f"{seed_artist or ''} {seed_title or ''}".strip()
    if not seed_q:
        return None

    cands = []
    # 1a) Texte libre sans artiste explicite (« selfish girl ordinary kid »,
    #     extrait TikTok…) : recherche CROISÉE artiste + titre (smart_search).
    #     L'ancienne notation donnait 100 % à tout morceau dont le titre est
    #     contenu dans la requête -> le 1er résultat YT gagnait (Sophie Simmons).
    # Artiste connu (« Artiste - Titre », Shazam) : même recherche croisée,
    # avec le séparateur explicite -> l'artiste DOIT correspondre (l'ancienne
    # notation donnait 100 % à « Make You Feel My Love » pour « Irish Made Feel »).
    # Lien direct : on garde l'ancienne méthode (artiste = nom de la chaîne).
    yt = ytm()
    if yt is not None and not direct:
        sq = f"{seed_title} - {seed_artist}" if seed_artist and seed_title else seed_q
        try:
            # Les deux ordres : « Titre - Artiste » tapé à l'envers se retrouve aussi
            pairs = ([(seed_title, seed_artist), (seed_artist, seed_title)]
                     if seed_artist and seed_title else None)
            best_t, alts_t, sure = smart_search.find_track(sq, n_alts=4, pairs=pairs)
            # Source fiable (Shazam) : un très bon score suffit, même si une
            # variante (« extended »…) le talonne.
            if trusted and best_t is not None and best_t.score >= 0.85:
                sure = True
        except Exception as e:
            print(f"[smart] échec ({e})", flush=True)
            best_t, alts_t, sure = None, [], False
        found = [t for t in ([best_t] + alts_t if best_t else []) if t.score >= 0.3]
        if not sure:
            # pas sûr : on départage par tes goûts (biblio / écoutes)
            for t in found:
                t.score = round(t.score + owned.taste_bonus(t.artists), 3)
            found.sort(key=lambda t: t.score, reverse=True)
        for i, t in enumerate(found):
            conf = int(round(t.score * 100)) - _junk_penalty(seed_q, t.title, t.artists)
            if i == 0:
                # confiant -> au moins le seuil ; sinon plafonné sous le seuil
                # (même avec le bonus iTunes +8) -> quarantaine avec boutons.
                conf = max(conf, config.CONFIDENCE) if sure else min(conf, config.CONFIDENCE - 10)
            else:
                conf = min(conf, config.CONFIDENCE - 10)
            cands.append({"title": t.title, "artist": t.artists,
                          "album": t.album or None, "cover": t.cover or None,
                          "videoId": t.video_id, "conf": conf,
                          "sure": bool(sure and i == 0)})
        cands.sort(key=lambda c: c["conf"], reverse=True)
        cands = cands[:3]

    # 1b) YouTube Music : résultats structurés (artiste/titre/album/videoId)
    smart_ran = yt is not None and not direct
    if yt is not None and not cands and not smart_ran:
        try:
            results = yt.search(seed_q, filter="songs", limit=6)
        except Exception:
            results = []
        for r in results:
            if r.get("resultType") not in (None, "song", "video"):
                continue
            title = r.get("title") or ""
            if not title:
                continue
            artist = ", ".join(a["name"] for a in (r.get("artists") or [])
                               if a.get("name"))
            album = (r.get("album") or {}).get("name") \
                if isinstance(r.get("album"), dict) else None
            thumbs = r.get("thumbnails") or []
            score = (_match_score(seed_artist, seed_title, artist, title)
                     - _junk_penalty(seed_q, title, artist))
            cands.append({
                "title": title, "artist": artist, "album": album,
                "cover": thumbs[-1]["url"] if thumbs else None,
                "videoId": r.get("videoId"), "conf": score})
        cands.sort(key=lambda c: c["conf"], reverse=True)
        seen, uniq = set(), []
        for c in cands:                               # dédupe par videoId/titre
            k = c.get("videoId") or (c["artist"], c["title"])
            if k in seen:
                continue
            seen.add(k)
            uniq.append(c)
        cands = uniq[:3]

    best = cands[0] if cands else None

    # 2) iTunes / Deezer : confirme / complète album + pochette carrée (ou
    #    identifie si YouTube Music est absent).
    ext = itunes_lookup(seed_artist, seed_title) or deezer_lookup(seed_artist, seed_title)
    if best is None and ext:
        best = {"title": ext["title"], "artist": ext["artist"],
                "album": ext["album"], "cover": ext["cover"],
                "videoId": None, "conf": ext["score"]}
        cands = [best]
    elif best is not None and ext:
        if similarity(f"{best['artist']} {best['title']}",
                      f"{ext['artist']} {ext['title']}") >= 70:
            best["conf"] = min(100, best["conf"] + 8)
            if not best.get("album"):
                best["album"] = ext.get("album")
            if ext.get("cover"):
                best["cover"] = ext["cover"]          # pochette carrée > miniature

    if best is not None:
        best["candidates"] = cands or [best]
    return best


def yt_link(c):
    """Lien d'écoute pour vérifier un candidat (YouTube Music si on a l'ID,
    sinon une recherche YouTube)."""
    vid = c.get("videoId")
    if c.get("url") and not vid:                     # SoundCloud
        return c["url"]
    if vid:
        return f"https://music.youtube.com/watch?v={vid}"
    q = urllib.parse.quote_plus(f"{c.get('artist') or ''} {c.get('title') or ''}".strip())
    return f"https://www.youtube.com/results?search_query={q}"
