"""
Pochettes de playlists au style de Lyrathek.

Même univers que le site : fond spatial (#05060f), nébuleuses violet / cyan /
magenta + une couleur propre à la playlist, une CONSTELLATION dessinée au
centre (étoile principale dorée comme Véga dans le logo), titre en Fraunces
avec le dégradé de la marque, petit « ✦ LYRA » en haut.

- Playlists de Lyrathek (fêtes, automatiques, découvertes, Mes demandes) :
  constellation en forme de symbole (sapin, cœur, soleil, horloge…).
- Playlists faites par les comptes : constellation unique tirée du nom (le
  même nom donne toujours la même pochette), couleur tirée du nom aussi.

Polices : fonts/ (licence OFL).
"""
import hashlib
import io
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from ..i18n import mark, tr

FONTS = Path(__file__).resolve().parent.parent / "fonts"
SPACE = (5, 6, 15)
STAR = (255, 216, 135)
VIOLET, CYAN, MAGENTA = (139, 124, 255), (94, 230, 224), (255, 119, 194)
BRAND = [(255, 237, 194), VIOLET, CYAN]          # dégradé du mot « Lyrathek »


def _font(name, size):
    return ImageFont.truetype(str(FONTS / name), size)


def _closed(pts):
    return [(i, (i + 1) % len(pts)) for i in range(len(pts))]


def _ring(cx, cy, rx, ry, n, start=-90):
    return [(cx + rx * math.cos(math.radians(start + 360 * i / n)),
             cy + ry * math.sin(math.radians(start + 360 * i / n))) for i in range(n)]


# Constellations (coordonnées sur 10 x 10). « main » = l'étoile dorée.
def _shapes():
    S = {}
    # Lyre (le logo du site)
    S["lyre"] = dict(pts=[(6.5, 1.0), (5.3, 3.6), (8.3, 4.1), (5.7, 7.6), (7.9, 8.0)],
                     edges=[(0, 1), (1, 2), (1, 3), (2, 4), (3, 4)], main=0)
    # Sapin (contour en 3 étages + tronc)
    t = [(5, .6), (3.4, 3.2), (4.3, 3.2), (2.3, 5.8), (3.4, 5.8), (1.2, 8.3), (8.8, 8.3),
         (6.6, 5.8), (7.7, 5.8), (5.7, 3.2), (6.6, 3.2), (5, 8.3), (5, 9.5)]
    S["noel"] = dict(pts=t, edges=_closed(range(11)) + [(11, 12)], main=0)
    # Flûte de champagne + bulles
    S["nouvel-an"] = dict(pts=[(3.6, .8), (6.4, .8), (6.0, 3.6), (5, 5.4), (4.0, 3.6), (5, 8.6),
                               (3.6, 9.2), (6.4, 9.2), (7.4, 1.6), (8.2, .6), (7.8, 3.0)],
                          edges=[(0, 1), (1, 2), (2, 3), (3, 4), (4, 0), (3, 5), (5, 6), (5, 7)],
                          main=9)
    # Cœur
    S["saint-valentin"] = dict(pts=[(5, 2.6), (6.6, 1.2), (8.6, 1.6), (9.3, 3.6), (8.0, 6.2), (5, 9.0),
                                    (2.0, 6.2), (.7, 3.6), (1.4, 1.6), (3.4, 1.2)],
                               edges=_closed(range(10)), main=5)
    # Œuf
    egg = _ring(5, 5.4, 3.0, 4.0, 9)
    egg = [(x, y - (0.6 if y < 5 else 0)) for x, y in egg]
    S["paques"] = dict(pts=egg + [(5, 5.2)], edges=_closed(egg), main=0)
    # Deux croches
    S["fete-musique"] = dict(pts=[(2.4, 8.2), (3.4, 7.6), (3.4, 2.2), (7.6, 1.2), (7.6, 6.6), (6.6, 7.2)],
                             edges=[(0, 1), (1, 2), (2, 3), (3, 4), (4, 5)], main=3)
    # Soleil
    sun = _ring(5, 5, 1.8, 1.8, 6)
    rays = _ring(5, 5, 4.4, 4.4, 6)
    S["ete"] = dict(pts=sun + rays + [(5, 5)],
                    edges=_closed(range(6)) + [(i, i + 6) for i in range(6)], main=12)
    # Croissant de lune + étoile
    outer = _ring(5, 5, 4, 4, 9, start=40)[:7]
    inner = [(x + 1.6, y - .6) for x, y in _ring(5, 5, 3.0, 3.2, 9, start=40)[:7]]
    S["halloween"] = dict(pts=outer + inner[::-1] + [(8.6, 1.2)],
                          edges=[(i, i + 1) for i in range(13)] + [(13, 0)], main=14)
    # Couronne (incontournables)
    S["top"] = dict(pts=[(1.2, 8.0), (8.8, 8.0), (9.2, 2.6), (7.0, 5.4), (5, 1.4), (3.0, 5.4), (.8, 2.6)],
                    edges=_closed(range(7)), main=4)
    # Horloge (à redécouvrir)
    clock = _ring(5, 5, 4.0, 4.0, 10)
    S["again"] = dict(pts=clock + [(5, 5), (5, 2.0), (7.2, 5.8)],
                      edges=_closed(range(10)) + [(10, 11), (10, 12)], main=11)
    # Étincelle (nouveautés)
    S["new"] = dict(pts=[(5, .4), (5.9, 4.1), (9.6, 5), (5.9, 5.9), (5, 9.6), (4.1, 5.9), (.4, 5),
                         (4.1, 4.1), (8.4, 1.4), (8.9, 2.6)],
                    edges=_closed(range(8)) + [(8, 9)], main=0)
    # Dé (mix)
    S["mix"] = dict(pts=[(1.6, 1.6), (8.4, 1.6), (8.4, 8.4), (1.6, 8.4), (3.4, 3.4), (5, 5), (6.6, 6.6),
                         (6.6, 3.4), (3.4, 6.6)],
                    edges=_closed(range(4)), main=5)
    # Globe (découvertes)
    g = _ring(5, 5, 4.2, 4.2, 12)
    S["discover"] = dict(pts=g + [(5, .8), (3.2, 5), (5, 9.2), (6.8, 5)],
                         edges=_closed(range(12)) + [(12, 13), (13, 14), (14, 15), (15, 12),
                                                     (9, 3)], main=12)
    S["demandes"] = S["lyre"]
    return S


SHAPES = _shapes()

# Couleur propre (nébuleuse) de chaque playlist de Lyrathek
ACCENTS = {"noel": (214, 58, 70), "nouvel-an": (220, 180, 70), "saint-valentin": (255, 79, 123),
           "paques": (122, 211, 137), "fete-musique": (255, 138, 61), "ete": (255, 170, 50),
           "halloween": (255, 122, 26), "top": STAR, "again": (176, 124, 255),
           "new": CYAN, "mix": MAGENTA, "discover": (61, 220, 151), "demandes": STAR}
PALETTE = [(255, 119, 194), (94, 230, 224), (255, 216, 135), (61, 220, 151), (255, 138, 61),
           (176, 124, 255), (58, 134, 255), (255, 79, 123), (122, 211, 137)]


def _seed(text):
    return int(hashlib.sha1(text.encode("utf-8")).hexdigest()[:12], 16)


def random_shape(seed, n=None):
    """Constellation tirée au sort (même graine = même dessin) : 6 à 8 étoiles
    bien espacées, reliées comme un arbre (au plus proche), + 1 boucle."""
    rnd = random.Random(seed)
    n = n or rnd.randint(6, 8)
    pts = []
    while len(pts) < n:
        p = (rnd.uniform(.8, 9.2), rnd.uniform(.8, 9.2))
        if all(math.dist(p, q) > 2.2 for q in pts):
            pts.append(p)
    done, edges = {0}, []
    while len(done) < n:                      # arbre couvrant minimal (Prim)
        a, b = min(((i, j) for i in done for j in range(n) if j not in done),
                   key=lambda e: math.dist(pts[e[0]], pts[e[1]]))
        edges.append((a, b))
        done.add(b)
    deg = {i: sum(i in e for e in edges) for i in range(n)}
    leaves = [i for i in range(n) if deg[i] == 1]
    if len(leaves) >= 2 and rnd.random() < .6:
        a, b = sorted(leaves, key=lambda i: pts[i][1])[:2]
        if math.dist(pts[a], pts[b]) < 5:
            edges.append((a, b))
    return dict(pts=pts, edges=edges, main=rnd.randrange(n))


def _blob(size, xy, r, color, alpha):
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(layer).ellipse([xy[0] - r, xy[1] - r, xy[0] + r, xy[1] + r],
                                  fill=color + (alpha,))
    return layer.filter(ImageFilter.GaussianBlur(r * .55))


def _glow(img, xy, r, color, alpha=170):
    img.alpha_composite(_blob(img.size[0], xy, r, color, alpha))


def _wrap(draw, text, font, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= width or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _gradient_text(img, lines, font, x, y, lh):
    """Titre avec le dégradé de la marque (crème -> violet -> cyan)."""
    W, H = img.size
    mask = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(mask)
    for i, line in enumerate(lines):
        d.text((x, y + i * lh), line, font=font, fill=255)
    grad = Image.new("RGBA", (W, H))
    gd = ImageDraw.Draw(grad)
    for gx in range(W):
        t = gx / W * 1.15
        a, b, k = (BRAND[0], BRAND[1], t / .55) if t < .55 else (BRAND[1], BRAND[2], (t - .55) / .6)
        k = max(0, min(1, k))
        gd.line([(gx, 0), (gx, H)], fill=tuple(round(a[c] + (b[c] - a[c]) * k) for c in range(3)) + (255,))
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    shadow.putalpha(mask.filter(ImageFilter.GaussianBlur(10)).point(lambda v: v * .6))
    img.alpha_composite(shadow)
    grad.putalpha(mask)
    img.alpha_composite(grad)


def clean_title(t):
    """Retire ce que la police ne sait pas dessiner (émojis…)."""
    ok = "".join(c if ord(c) < 0x2000 or c in "’‘“”–—…€✦" else " " for c in str(t or ""))
    return " ".join(ok.split())


def render(title, subtitle="", shape=None, accent=None, seed=None, size=600, quality=90):
    """JPEG (bytes) de la pochette. shape : clé de SHAPES, dict, ou None
    (constellation tirée du titre)."""
    seed = seed or title
    title = clean_title(title) or "Playlist"
    S = 1200                                     # dessin en grand puis réduit (net)
    k = S / 600
    seed = _seed(seed)
    rnd = random.Random(seed)
    if isinstance(shape, str):
        shp = SHAPES.get(shape) or random_shape(seed)
        accent = accent or ACCENTS.get(shape)
    else:
        shp = shape or random_shape(seed)
    accent = accent or PALETTE[seed % len(PALETTE)]

    img = Image.new("RGBA", (S, S), SPACE + (255,))
    # nébuleuses : couleurs de Lyrathek + couleur de la playlist
    others = [c for c in (VIOLET, CYAN, MAGENTA) if c != accent]
    rnd.shuffle(others)
    img.alpha_composite(_blob(S, (S * rnd.uniform(.1, .3), S * rnd.uniform(.05, .25)), S * .42, accent, 150))
    img.alpha_composite(_blob(S, (S * rnd.uniform(.75, .95), S * rnd.uniform(.3, .55)), S * .40, others[0], 110))
    img.alpha_composite(_blob(S, (S * rnd.uniform(.3, .6), S * 1.05), S * .45, others[1], 90))
    # champ d'étoiles
    d = ImageDraw.Draw(img)
    for _ in range(140):
        x, y = rnd.uniform(0, S), rnd.uniform(0, S)
        r = rnd.choice([.8, 1, 1.2, 1.6, 2.2]) * k
        a = rnd.randint(60, 200)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, a))
    # voile sombre vers le bas (lisibilité du titre)
    veil = Image.new("L", (1, S))
    for y in range(S):
        veil.putpixel((0, y), int(max(0, (y / S - .45) / .55) ** 1.4 * 215))
    dark = Image.new("RGBA", (S, S), SPACE + (255,))
    dark.putalpha(veil.resize((S, S)))
    img.alpha_composite(dark)

    # constellation dans la zone haute
    bx, by, bw, bh = S * .22, S * .09, S * .56, S * .50
    pts = [(bx + x / 10 * bw, by + y / 10 * bh) for x, y in shp["pts"]]
    lines = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lines)
    for a, b in shp["edges"]:
        ld.line([pts[a], pts[b]], fill=(205, 212, 255, 150), width=round(2.2 * k))
    img.alpha_composite(lines.filter(ImageFilter.GaussianBlur(1.6 * k)))
    img.alpha_composite(lines)
    d = ImageDraw.Draw(img)
    for i, (x, y) in enumerate(pts):
        if i == shp.get("main"):
            continue
        r = rnd.uniform(4.2, 6.2) * k
        _glow(img, (x, y), r * 3.2, (200, 210, 255), 70)
        d = ImageDraw.Draw(img)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(232, 236, 255, 255))
    mx, my = pts[shp.get("main", 0)]
    _glow(img, (mx, my), 60 * k, STAR, 120)
    _glow(img, (mx, my), 22 * k, STAR, 200)
    d = ImageDraw.Draw(img)
    rm = 9 * k
    d.ellipse([mx - rm, my - rm, mx + rm, my + rm], fill=STAR + (255,))

    # « ✦ LYRA »
    lab = _font("Inter-SemiBold.ttf", round(19 * k))
    sx, sy, s4 = 46 * k, 44 * k, 9 * k
    d.polygon([(sx, sy - s4), (sx + s4 * .28, sy - s4 * .28), (sx + s4, sy), (sx + s4 * .28, sy + s4 * .28),
               (sx, sy + s4), (sx - s4 * .28, sy + s4 * .28), (sx - s4, sy), (sx - s4 * .28, sy - s4 * .28)],
              fill=STAR)
    d.text((sx + 18 * k, sy), "LYRA", font=lab, fill=STAR, anchor="lm", spacing=0)

    # titre (jusqu'à 3 lignes, taille adaptée) + sous-titre
    width = S - 92 * k
    for fs in (82, 74, 66, 58, 52, 46, 40):
        font = _font("Fraunces-SemiBold.ttf", round(fs * k))
        tl = _wrap(d, title.strip() or "Playlist", font, width)
        if len(tl) <= 3 and all(d.textlength(t, font=font) <= width for t in tl):
            break
    tl = tl[:3]
    lh = round(fs * 1.04 * k)
    sub_h = 34 * k if subtitle else 0
    ty = S - 52 * k - sub_h - lh * len(tl)
    _gradient_text(img, tl, font, round(44 * k), round(ty), lh)
    if subtitle:
        d = ImageDraw.Draw(img)
        d.text((46 * k, S - 48 * k), subtitle, font=_font("Inter-SemiBold.ttf", round(21 * k)),
               fill=(220, 224, 245, 210), anchor="ls")

    out = img.convert("RGB").resize((size, size), Image.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, "JPEG", quality=quality, optimize=True)
    return buf.getvalue()


# Pochettes des playlists de Lyrathek : clé -> (titre, sous-titre)





# =============================================================================
# Pochettes « façon YouTube Music / Spotify » : collage des pochettes des
# morceaux de la playlist + bandeau aux couleurs de Lyrathek + gros titre.
# =============================================================================
from PIL import ImageOps  # noqa: E402

GREEN, BLUE, ORANGE, PINK, RED = (61, 220, 151), (58, 134, 255), (255, 138, 61), (255, 79, 123), (214, 58, 70)

# Couleurs du bandeau des playlists de Lyrathek
LYRA_COLORS = {
    "top": (STAR, MAGENTA), "again": (VIOLET, MAGENTA), "new": (CYAN, VIOLET),
    "mix": (MAGENTA, CYAN), "discover": (GREEN, CYAN), "demandes": (VIOLET, CYAN),
    "noel": (RED, (31, 138, 91)), "nouvel-an": (STAR, VIOLET), "saint-valentin": (PINK, MAGENTA),
    "paques": ((122, 211, 137), STAR), "fete-musique": (ORANGE, MAGENTA),
    "ete": ((255, 170, 50), (255, 111, 89)), "halloween": ((255, 122, 26), (106, 27, 154)),
}

# Ambiance d'une playlist faite par un compte : mots du titre, puis genres
MOODS = [
    (["romantique", "romance", "love", "amour", "coeur", "valentin", "couple", "bisou", "crush"], (PINK, MAGENTA)),
    (["energie", "sport", "muscu", "fitness", "gym", "workout", "run", "running", "course", "cardio",
      "hype", "motivation", "boost"], (ORANGE, STAR)),
    (["chill", "detente", "relax", "calme", "sommeil", "sleep", "dormir", "lofi", "lo fi", "zen",
      "pluie", "rain", "douce", "doux"], (CYAN, BLUE)),
    (["concentration", "focus", "travail", "taf", "etude", "etudes", "work", "study", "code",
      "coding", "revision", "revisions"], (BLUE, VIOLET)),
    (["fete", "soiree", "party", "club", "danse", "dance", "apero", "teuf"], (MAGENTA, VIOLET)),
    (["rap", "hip hop", "hiphop", "drill", "trap", "rnb", "r b"], (STAR, ORANGE)),
    (["rock", "metal", "punk", "hard", "grunge"], (RED, (60, 45, 90))),
    (["triste", "sad", "melancolie", "pleurer", "nostalgie", "nostalgique", "seul"], ((110, 120, 200), (45, 50, 100))),
    (["voiture", "road", "route", "trajet", "drive", "roadtrip", "road trip", "vacances"], ((255, 170, 50), MAGENTA)),
    (["gaming", "jeu", "jeux", "game", "games", "manga", "anime", "otaku"], (GREEN, VIOLET)),
    (["noel", "christmas", "xmas"], LYRA_COLORS["noel"]),
    (["ete", "summer", "soleil", "plage"], LYRA_COLORS["ete"]),
    (["halloween"], LYRA_COLORS["halloween"]),
]
GENRE_MOODS = [
    (["rap", "hip hop", "hip-hop", "trap", "drill", "r&b", "rnb"], (STAR, ORANGE)),
    (["rock", "metal", "punk", "grunge", "hardcore"], (RED, (60, 45, 90))),
    (["electro", "edm", "house", "techno", "dubstep", "dance", "trance", "drum", "bass", "hardstyle",
      "hardtekk", "phonk"], (MAGENTA, CYAN)),
    (["ambient", "lofi", "lo-fi", "chill", "classical", "classique", "piano", "soundtrack"], (CYAN, BLUE)),
    (["pop", "k-pop", "kpop", "j-pop", "jpop", "variete", "variété"], (MAGENTA, STAR)),
    (["jazz", "soul", "blues", "funk"], (STAR, VIOLET)),
    (["reggae", "latin", "reggaeton", "afro", "dancehall"], ((255, 170, 50), GREEN)),
]


def _words(s):
    import re as _re
    import unicodedata as _u
    s = _u.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return " " + _re.sub(r"[^a-z0-9&]+", " ", s).strip() + " "


def _hue_colors(images):
    """Couleur moyenne des pochettes -> la plus proche de la palette de Lyrathek."""
    import colorsys
    pal = [VIOLET, CYAN, MAGENTA, STAR, GREEN, BLUE, ORANGE, PINK, RED]
    tot, n = [0, 0, 0], 0
    for im in images:
        for c in im.convert("RGB").resize((24, 24)).getdata():
            h, l_, sat = colorsys.rgb_to_hls(*(v / 255 for v in c))
            if sat > .25 and .2 < l_ < .85:         # couleurs vives seulement
                tot = [a + b for a, b in zip(tot, c)]
                n += 1
    if not n:
        return (VIOLET, CYAN)
    avg = [v / n for v in tot]
    best = min(pal, key=lambda p: sum((a - b) ** 2 for a, b in zip(avg, p)))
    second = {VIOLET: CYAN, CYAN: VIOLET, MAGENTA: VIOLET, STAR: MAGENTA, GREEN: CYAN,
              BLUE: VIOLET, ORANGE: MAGENTA, PINK: MAGENTA, RED: VIOLET}[best]
    return (best, second)


def mood_colors(title, genres=(), images=()):
    """Couleurs du bandeau : mots du titre, sinon genres des morceaux, sinon
    teinte des pochettes."""
    t = _words(title)
    for words, cols in MOODS:
        if any(f" {w} " in t for w in words):
            return cols
    count = {}
    for g in genres:
        g = _words(g)
        for i, (words, _) in enumerate(GENRE_MOODS):
            if any(f" {w} " in g or w in g.strip() for w in words):
                count[i] = count.get(i, 0) + 1
    if count:
        return GENRE_MOODS[max(count, key=count.get)][1]
    return _hue_colors(images)


def _grid(images, S):
    """Collage : 1 pochette pleine, 2 côte à côte, 3 (une grande + deux), 4 en grille."""
    can = Image.new("RGB", (S, S), SPACE)
    ims = [im.convert("RGB") for im in images[:4]]
    n = len(ims)
    h = S // 2
    if n == 1:
        can.paste(ImageOps.fit(ims[0], (S, S)), (0, 0))
    elif n == 2:
        can.paste(ImageOps.fit(ims[0], (h, S)), (0, 0))
        can.paste(ImageOps.fit(ims[1], (S - h, S)), (h, 0))
    elif n == 3:
        can.paste(ImageOps.fit(ims[0], (h, S)), (0, 0))
        can.paste(ImageOps.fit(ims[1], (S - h, h)), (h, 0))
        can.paste(ImageOps.fit(ims[2], (S - h, S - h)), (h, h))
    else:
        for i, im in enumerate(ims):
            can.paste(ImageOps.fit(im, (h, h)), ((i % 2) * h, (i // 2) * h))
    return can


def _fit_title(d, title, max_w, sizes, max_lines=2):
    for fs in sizes:
        font = _font("Inter-ExtraBold.ttf", fs)
        lines = _wrap(d, title, font, max_w)
        if len(lines) <= max_lines and all(d.textlength(t, font=font) <= max_w for t in lines):
            return font, fs, lines
    return font, fs, lines[:max_lines]


def render_mix(images, title, colors=None, badge=None, sub=None, size=600, quality=90):
    """Pochette façon YouTube Music aux couleurs de Lyrathek. images : PIL.Image
    (pochettes des morceaux, les plus représentatives d'abord)."""
    title = clean_title(title) or "Playlist"
    if not images:
        return render(title, sub or "Playlist", seed=title)
    S = 1200
    c1, c2 = colors or mood_colors(title, images=images)
    base = _grid(images, S).convert("RGBA")
    # teinte légère pour unifier les pochettes
    tint = Image.new("RGBA", (S, S), c1 + (34,))
    base.alpha_composite(tint)
    # mise en page du titre (le bandeau s'adapte à 1 ou 2 lignes)
    d = ImageDraw.Draw(base)
    pad = 58
    badge_w = 0
    if badge:
        bf = _font("Inter-ExtraBold.ttf", 118)
        badge_w = d.textlength(str(badge), font=bf) + 36
    font, fs, lines = _fit_title(d, title, S - 2 * pad - badge_w, (150, 132, 118, 104, 92, 82, 72))
    lh = int(fs * 1.02)
    sub_h = 58 if sub else 0
    y0 = S - pad - sub_h - lh * len(lines) + int(fs * .08)
    # bandeau en dégradé (c1 -> c2), presque opaque, fondu court vers le haut
    grad = Image.new("RGBA", (S, 1))
    for x in range(S):
        k = x / (S - 1)
        grad.putpixel((x, 0), tuple(round(c1[i] + (c2[i] - c1[i]) * k) for i in range(3)) + (255,))
    grad = grad.resize((S, S))
    full = min(int(S * .70), y0 - 46)
    top = full - 110
    alpha = Image.new("L", (1, S), 0)
    for y in range(S):
        a = 244 if y >= full else int(244 * ((y - top) / (full - top)) ** 1.6) if y > top else 0
        alpha.putpixel((0, y), a)
    grad.putalpha(alpha.resize((S, S)))
    base.alpha_composite(grad)
    # quelques étoiles dans le bandeau (touche Lyrathek)
    rnd = random.Random(_seed(title))
    st = ImageDraw.Draw(base)
    for _ in range(26):
        x, y = rnd.uniform(0, S), rnd.uniform(full + 10, S - 6)
        r = rnd.choice([1.4, 2, 2.6])
        st.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, rnd.randint(70, 170)))

    shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    for i, line in enumerate(lines):
        sd.text((pad, y0 + i * lh), line, font=font, fill=(0, 0, 0, 120))
    base.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(14)))
    d = ImageDraw.Draw(base)
    for i, line in enumerate(lines):
        d.text((pad, y0 + i * lh), line, font=font, fill=(255, 255, 255, 255))
    if badge:
        d.text((S - pad, y0 + (len(lines) - 1) * lh), str(badge), font=bf,
               fill=(255, 255, 255, 235), anchor="ra")
    if sub:
        d.text((pad + 4, S - pad), sub, font=_font("Inter-SemiBold.ttf", 40),
               fill=(255, 255, 255, 215), anchor="ls")
    # pastille Lyrathek (comme l'icône en haut à gauche de YouTube Music)
    cx, cy, r = 70, 70, 34
    chip = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(chip).ellipse([cx - r, cy - r, cx + r, cy + r], fill=SPACE + (190,))
    base.alpha_composite(chip)
    d = ImageDraw.Draw(base)
    s4 = 20
    d.polygon([(cx, cy - s4), (cx + s4 * .28, cy - s4 * .28), (cx + s4, cy), (cx + s4 * .28, cy + s4 * .28),
               (cx, cy + s4), (cx - s4 * .28, cy + s4 * .28), (cx - s4, cy), (cx - s4 * .28, cy - s4 * .28)],
              fill=STAR)
    out = base.convert("RGB").resize((size, size), Image.LANCZOS)
    buf = io.BytesIO()
    out.save(buf, "JPEG", quality=quality, optimize=True)
    return buf.getvalue()


# Titres affichés sur les pochettes des playlists de Lyrathek
LYRA_TITLES = {
    "top": mark("Mes incontournables"), "again": mark("À redécouvrir"), "new": mark("Nouveautés pour toi"),
    "mix": mark("Mix découverte"), "discover": mark("Découvertes"), "demandes": mark("Mes demandes"),
    "noel": mark("Noël"), "nouvel-an": mark("Nouvel An"), "saint-valentin": mark("Saint-Valentin"),
    "paques": mark("Pâques"), "fete-musique": mark("Fête de la musique"), "ete": mark("Été"), "halloween": mark("Halloween"),
}


def lyra_mix(key, images, badge=None):
    return render_mix(images, tr(LYRA_TITLES.get(key, key)), colors=LYRA_COLORS.get(key), badge=badge)
