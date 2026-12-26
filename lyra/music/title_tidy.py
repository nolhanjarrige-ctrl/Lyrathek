"""Nettoyage des titres de vidéos de labels / chaînes YouTube.

Sans dépendance.

    >>> tidy("NoCopyrightSounds", "Unknown Brain - Wonder | Trap | NCS - Copyright Free Music")
    ('Unknown Brain', 'Wonder')
"""
import re
import unicodedata

# Chaînes YouTube qui publient la musique des AUTRES : leur nom n'est jamais
# l'artiste (labels libres de droits, chaînes Nightcore / compilations).
_CHANNELS = {
    "ncs", "nocopyrightsounds", "ncs - no copyright sounds", "nightcore",
    "nightcore hq", "nightcore - topic", "syrex", "nightcorereality",
    "trap nation", "chill nation", "bass nation", "house nation", "proximity",
    "mrsuicidesheep", "majestic casual", "selected.", "selected", "kpm music",
    "magic music", "monstercat uncaged", "monstercat instinct", "argofox",
    "audio library", "audio library — music for content creators",
    "vibe music", "frequency", "7clouds", "taz network",
}
# « Titre | Genre | NCS - Copyright Free Music » : suffixe de label en fin.
_RE_LABEL_TAIL = re.compile(
    r"\s*[-–—]\s*(copyright free music|copyright free|no copyright sounds?|"
    r"ncs release|ncs|free download|royalty free)\s*$", re.I)
# Séparateurs de segments « | » / « ｜ » (et « _ » quand le nom a été assaini).
_RE_SEGMENTS = re.compile(r"\s+[|｜]\s+|\s+_\s+")
# Préfixe 【Touhou】 / [Nightcore] en tête de titre.
_RE_LEAD_TAG = re.compile(r"^\s*(【[^】]*】|\[[^\]]*\])\s*")


_RE_DASH = re.compile(r"\s[-–—]\s")


def _same(a, b):
    """Même nom, à la casse / aux accents / à la ponctuation près."""
    n = lambda x: re.sub(r"[^\w]+", "", unicodedata.normalize("NFKD", (x or "").lower()))
    a, b = n(a), n(b)
    # « Nomad » / « NomadOff » / « NOMAD Official » : la chaîne de l'artiste
    return bool(a) and (a == b or (len(a) >= 4 and b.startswith(a)
                                   and re.fullmatch(r"(off(icial)?|music|tv|vevo|\d+|[a-z]\d+\w*)?",
                                                    b[len(a):]) is not None))


def _is_channel(name):
    n = (name or "").strip().lower()
    return bool(n) and (n in _CHANNELS or n.endswith(" nation")
                        or n.startswith("nightcore"))


def clean_artist(artist):
    """Retire les noms de chaînes d'une liste d'artistes :
    « The Ambient Home, lone boy » -> « lone boy ». Si tout est chaîne, renvoie
    la valeur d'origine (mieux qu'un artiste vide)."""
    if not artist:
        return artist
    parts = [p.strip() for p in re.split(r"\s*,\s*|\s+&\s+", artist) if p.strip()]
    keep = [p for p in parts if not _is_channel(p)]
    if not keep or len(keep) == len(parts):
        return artist
    return ", ".join(keep)


def tidy(uploader, title):
    """Amorce propre pour un lien direct (YouTube…). Les vidéos de labels et
    de chaînes ont un titre « Artiste - Titre | Genre | NCS - Copyright Free
    Music » publié par une chaîne qui n'est pas l'artiste. On garde le 1er
    segment, on retire le suffixe de label et le préfixe 【…】, puis on sépare
    « Artiste - Titre ». Une chaîne Nightcore n'est jamais l'artiste : on la
    retire et on garde « (Nightcore) » dans le titre (c'est une version voulue).
    Renvoie (artiste_ou_None, titre)."""
    t = (title or "").strip()
    if not t:
        return None, None
    up = (uploader or "").strip()
    up = re.sub(r"\s*-\s*topic$", "", up, flags=re.I)     # « X - Topic » = X
    nightcore = "nightcore" in f"{up} {t}".lower()
    t = _RE_LABEL_TAIL.sub("", t)
    segs = [x.strip() for x in _RE_SEGMENTS.split(t) if x.strip()]
    lead_artist = None
    if len(segs) > 1 and not _RE_DASH.search(segs[0]) and not _is_channel(segs[0]) \
            and (_same(segs[0], up) or _same(segs[0], (up or "").split(",")[0])):
        # « NOMAD | Titan » publié par la chaîne de l'artiste : Artiste | Titre
        lead_artist, segs = segs[0], segs[1:]
    t = segs[0] if segs else t
    t = _RE_LABEL_TAIL.sub("", t)
    if not lead_artist and not _RE_DASH.search(t) and up and not _is_channel(up):
        # « NOMAD   Titan » (chaîne « Nomad Off ») : le titre commence par le nom
        # de l'artiste-chaîne, séparé par des espaces -> Artiste / Titre
        words = re.split(r"(\s+)", t.strip())
        for k in (1, 2, 3):
            head = "".join(words[:2 * k - 1])
            rest = "".join(words[2 * k:]).strip()
            if rest and len(rest) >= 2 and _same(head, up):
                lead_artist, t = head.strip(), rest
                break
    t = _RE_LEAD_TAG.sub("", t).strip(" -–—•·")
    artist = None if _is_channel(up) else (clean_artist(up) or None)
    if lead_artist:
        artist = lead_artist
    parts = re.split(r"\s[-–—]\s", t, maxsplit=1)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        left, right = parts[0].strip(), parts[1].strip()
        if _is_channel(left):
            t = right                     # « Nightcore - My Demons »
        else:
            artist, t = left, right       # « Artiste - Titre » prime sur la chaîne
    if nightcore and "nightcore" not in t.lower():
        t = f"{t} (Nightcore)"
    _LAST["from_channel"] = bool(lead_artist)
    return artist, (t.strip() or None)


# « (Official Music Video) », « [Lyrics] », « | Clip officiel » : ça décrit la vidéo, pas le morceau.
# Tous les mots doivent en être : « (Official Remix) » reste.
_STRONG = (r"(?:official|officiel(?:le)?|oficial|videoclip|video|vidéo|clip|audio|lyrics?|paroles|letra|visuali[sz]er"
           r"|hd|hq|4k|mv|m/v|explicit)")
_WEAK = r"(?:music|musique|musical|full|with|avec|in|en|version)"
_WORDS = rf"(?:{_WEAK}\s+)*{_STRONG}(?:\s+(?:{_STRONG}|{_WEAK}))*"
_RE_NOISE = re.compile(rf"\s*[(\[【]\s*{_WORDS}\s*[)\]】]|\s+[-–—|｜]\s+{_WORDS}\s*$"
                       rf"|\s+official\s+(?:music\s+|lyrics?\s+)?(?:video|audio)\s*$", re.I)


def clean_title(title, artist=None):
    """Le titre sans ce qui décrit la vidéo, ni le nom de l'artiste devant :
    « NOMAD - Titan (Official Video) [4K] » -> « Titan ». Remix, live, slowed, feat. restent."""
    t = re.sub(r"\s+", " ", title or "").strip()
    out = _RE_NOISE.sub("", t).strip()
    head, *rest = re.split(r"\s[-–—]\s", out, maxsplit=1)
    names = [artist or "", *re.split(r"\s*,\s*", artist or "")]
    if rest and rest[0].strip() and any(_plain(head) and _plain(head) == _plain(n) for n in names):
        out = rest[0].strip()
    return out or t


def _plain(x):
    return re.sub(r"[^\w]+", "", unicodedata.normalize("NFKC", x.lower()))


_LAST = {"from_channel": False}


def from_channel():
    """Le dernier tidy() a-t-il trouvé l'artiste DANS le titre, confirmé par le
    nom de la chaîne (« NOMAD | Titan » / « NOMAD   Titan » chez Nomad Off) ?"""
    return _LAST["from_channel"]


def artist_and_title(artist, title):
    """« Artiste - Titre (Official Video) » publié par une chaîne -> (artiste, titre)."""
    a, t = tidy(artist, title)
    return (a or artist or "").strip(), (t or title).strip()
