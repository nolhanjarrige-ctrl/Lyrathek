"""Deux sons sont-ils le même enregistrement ? Comparaison faite ici, sans service extérieur.

ffmpeg (chromaprint) résume un son en un nombre de 32 bits toutes les 0,12 s. On fait glisser
des passages de l'extrait sur tout le morceau, et on compte les bits qui diffèrent :

  - même version, même recompressée ou un peu bruitée : moins de 15 % ;
  - l'original d'une version accélérée ou ralentie : souvent entre 10 et 25 % ;
  - deux morceaux sans rapport : jamais moins de 27 % dans nos essais.

L'extrait est aussi essayé à d'autres vitesses : on sait ainsi qu'il est accéléré ou ralenti.
Une musique couverte par une voix ou enregistrée au micro dans une pièce ne passe pas le seuil.
"""
import functools
import subprocess
from concurrent.futures import ThreadPoolExecutor

SAME = 0.20                          # part de bits différents, au plus, pour la même version
RELATED = 0.25                       # … et pour le même morceau à une autre vitesse
SAME_SPEED = 0.03                    # écart de vitesse, au plus, pour une même version
CLIP_SECONDS, SONG_SECONDS = 45, 600
WINDOW = 80                          # nombres par passage comparé (10 s)
SHORTEST = 48                        # extrait trop court en dessous (6 s)

# Vitesse et hauteur ensemble (slowed, sped up, nightcore), puis vitesse seule (montage vidéo)
TAPE = [round(0.72 * 1.025 ** k, 3) for k in range(25)]
STRETCH = [0.8, 0.85, 0.9, 1.1, 1.15, 1.2, 1.25, 1.3]


@functools.cache
def available():
    try:
        p = subprocess.run(["ffmpeg", "-hide_banner", "-muxers"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return "chromaprint" in p.stdout


def fingerprint(path, seconds=SONG_SECONDS, af="anull"):
    """L'empreinte d'un son : 4 octets toutes les 0,12 s (vide s'il est illisible)."""
    p = subprocess.run(["ffmpeg", "-v", "error", "-t", str(seconds), "-i", str(path), "-vn", "-af", af,
                        "-ac", "1", "-ar", "11025", "-f", "chromaprint", "-fp_format", "raw", "-"],
                       capture_output=True, timeout=120)
    return p.stdout[:len(p.stdout) // 4 * 4] if p.returncode == 0 else b""


def _windows(raw):
    """Jusqu'à 4 passages répartis dans l'extrait. Le silence et les sons tenus ressemblent
    à n'importe quoi : ces passages-là sont écartés."""
    n = len(raw) // 4
    if n < SHORTEST:
        return []
    size = min(n, WINDOW)
    starts = sorted({round((n - size) * k / 3) for k in range(4)})
    parts = [raw[4 * s:4 * (s + size)] for s in starts]
    return [p for p in parts if len({p[k:k + 4] for k in range(0, len(p), 4)}) > size / 3]


class Clip:
    """Un extrait prêt à être comparé, à toutes les vitesses."""
    def __init__(self, path):
        def at(way):
            speed, af = way
            return speed, _windows(fingerprint(path, CLIP_SECONDS, af))
        ways = ([(1.0, "anull")]
                + [(v, f"aresample=44100,asetrate={round(44100 / v)},aresample=11025") for v in TAPE]
                + [(v, f"atempo={1 / v:.4f}") for v in STRETCH])
        with ThreadPoolExecutor(2) as pool:
            self.ways = [(v, parts) for v, parts in pool.map(at, ways) if parts]

    def compare(self, song):
        """(part de bits différents, vitesse de l'extrait) face à l'empreinte d'un morceau."""
        best = (1.0, 1.0)
        for speed, parts in self.ways:
            for part in parts:
                best = min(best, (_distance(part, song), speed))
        return best


def _distance(part, song):
    n, want, read = len(part), int.from_bytes(part, "little"), int.from_bytes
    return min(((read(song[k:k + n], "little") ^ want).bit_count()
                for k in range(0, len(song) - n + 1, 4)), default=8 * n) / (8 * n)
