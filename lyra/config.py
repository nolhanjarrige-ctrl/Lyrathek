"""Réglages de Lyrathek.

Un seul fichier (/etc/lyra/lyra.env, ou celui désigné par LYRA_CONFIG), au
format CLÉ=valeur. Une variable d'environnement du même nom passe devant le
fichier. Une valeur vide compte comme absente. Aucun mot de passe et aucune
adresse n'ont de valeur par défaut : voir lyra.env.example.
"""
import ipaddress
import os
import re
import secrets
import shutil
import sys
import tempfile
from pathlib import Path

CONFIG_FILE = Path(os.environ.get("LYRA_CONFIG") or "/etc/lyra/lyra.env")


def parse(text):
    """{clé: valeur} d'un fichier CLÉ=valeur (commentaires et guillemets admis)."""
    out = {}
    # « \n » seulement : splitlines() couperait aussi sur des caractères permis dans un mot
    # de passe. \ufeff : marque invisible que le Bloc-notes de Windows met au début
    for line in text.removeprefix("\ufeff").split("\n"):
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        out[key.strip()] = value
    return out


def _read_file():
    try:
        return parse(CONFIG_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as e:
        sys.exit(f"Lyrathek : fichier de réglages illisible ({CONFIG_FILE}) : {e}")


_FILE = _read_file()


def _str(key, default="", strip=True):
    """`strip` faux : garde les espaces mis entre guillemets dans le fichier (mots de passe)."""
    value = (os.environ.get(key) or "").strip() or _FILE.get(key) or default
    return value.strip() if strip else value


def _int(key, default, low=0, high=10**9):
    raw = _str(key, str(default))
    try:
        value = int(raw)
    except ValueError:
        value = None
    if value is None or not low <= value <= high:
        upto = f"de {low} à {high}" if high < 10**9 else f"à partir de {low}"
        sys.exit(f"Lyrathek : {key}={raw} n'est pas valide (nombre entier {upto} attendu).")
    return value


def _bool(key, default):
    """Un mot inconnu garde la valeur par défaut : il n'active jamais rien."""
    raw = _str(key).lower()
    if raw in ("1", "yes", "y", "oui", "o", "true", "vrai", "on", "enabled"):
        return True
    if raw in ("0", "no", "n", "non", "false", "faux", "off", "disabled"):
        return False
    if raw:
        print(f"Lyrathek : {key}={raw} n'est pas compris (1 = oui, 0 = non), "
              f"je garde {int(default)}.", file=sys.stderr, flush=True)
    return default


def _choice(key, default, allowed):
    value = _str(key, default).lower()
    if value not in allowed:
        sys.exit(f"Lyrathek : {key}={value} n'est pas valide "
                 f"(choix possibles : {', '.join(x for x in allowed if x)}).")
    return value


def _names(key, default=""):
    return {x.strip().lower() for x in _str(key, default).split(",") if x.strip()}


def _networks(key):
    out = []
    for x in _str(key).split(","):
        if x.strip():
            try:
                out.append(ipaddress.ip_network(x.strip(), strict=False))
            except ValueError:
                sys.exit(f"Lyrathek : {key} contient « {x.strip()} », qui n'est pas une "
                         "adresse IP ni un réseau.")
    return out


# --- Emplacements : données de Lyrathek et musique, séparées du code -------------
DATA_DIR = Path(_str("LYRA_DATA_DIR", "/var/lib/lyra"))
MUSIC_DIR = Path(_str("LYRA_MUSIC_DIR", "/music"))
MUSIC_SEEN = DATA_DIR / "music-seen"    # posé dès que ce dossier a contenu quelque chose
# Hors du dossier de musique, sinon Navidrome afficherait les morceaux retirés
TRASH_DIR = Path(_str("LYRA_TRASH_DIR", str(DATA_DIR / "trash")))
# Pas /tmp : c'est souvent de la mémoire vive, trop petite pour les téléchargements
# Vidé à chaque démarrage : dans un dossier choisi par la personne (/tmp, la musique…),
# Lyrathek n'utilise donc que le sien, caché pour que Navidrome ne le lise pas
TMP_DIR = Path(_str("LYRA_TMP_DIR")) / ".lyrathek-tmp" if _str("LYRA_TMP_DIR") else DATA_DIR / "tmp"

# --- Langue et présentation --------------------------------------------------
LANGUAGE = _choice("LYRA_LANGUAGE", "", ("", "fr", "en"))   # vide = celle du navigateur
MODE = _choice("LYRA_MODE", "full", ("simple", "full"))

# --- Navidrome ---------------------------------------------------------------
NAVIDROME_URL = _str("LYRA_NAVIDROME_URL").rstrip("/")
NAVIDROME_USER = _str("LYRA_NAVIDROME_USER")
NAVIDROME_PASSWORD = _str("LYRA_NAVIDROME_PASSWORD", strip=False)
# Adresse du Navidrome livré avec Lyrathek (Docker) : il est à Lyrathek seul, qui y crée le
# premier compte dès qu'il répond, pour qu'un inconnu ne puisse pas le faire avant
INCLUDED_NAVIDROME = _str("LYRA_INCLUDED_NAVIDROME").rstrip("/")

# --- Site --------------------------------------------------------------------
BIND = _str("LYRA_BIND", "0.0.0.0")
PORT = _int("LYRA_PORT", 8095, 1, 65535)
TRUSTED_PROXIES = _networks("LYRA_TRUSTED_PROXIES")
CLOUDFLARE = _bool("LYRA_CLOUDFLARE", False)         # croire l'en-tête CF-Connecting-IP
USERS = _names("LYRA_USERS")
ADMINS = _names("LYRA_ADMINS", NAVIDROME_USER)
SIGNUP = _bool("LYRA_SIGNUP", True)
SESSION_DAYS = _int("LYRA_SESSION_DAYS", 90, 1)
UPLOAD_MAX_MB = _int("LYRA_UPLOAD_MAX_MB", 25, 1)     # extrait à reconnaître
FILE_MAX_MB = _int("LYRA_FILE_MAX_MB", 200, 1)       # morceau ajouté à la bibliothèque
PUBLIC_URL = _str("LYRA_PUBLIC_URL").rstrip("/")     # adresse du site
LISTEN_URL = _str("LYRA_LISTEN_URL").rstrip("/")     # adresse de Navidrome pour les applis
PLAYER_URL = _str("LYRA_PLAYER_URL", LISTEN_URL)     # lecteur web

# --- Mises à jour de Lyrathek ------------------------------------------------
AUTO_UPDATE = _bool("LYRA_AUTO_UPDATE", False)
# Fichier où le programme de mise à jour note ce qu'il fait (vide = il n'y en a pas)
UPDATER = Path(_str("LYRA_UPDATER")) if _str("LYRA_UPDATER") else None

# --- Identification et téléchargement ----------------------------------------
# Rien n'est téléchargé tant que l'administrateur ne l'a pas activé lui-même
DOWNLOADS = _bool("LYRA_DOWNLOADS", False)
HOURLY_USER = _int("LYRA_HOURLY_USER", 20, 1)
HOURLY_TOTAL = _int("LYRA_HOURLY_TOTAL", 100, 1)
_near = Path(sys.executable).with_name("yt-dlp")     # installé dans le même venv
YTDLP = _str("LYRA_YTDLP", str(_near) if _near.exists() else "yt-dlp")
YTDLP_COOKIES = _str("LYRA_YTDLP_COOKIES")
YT_PLAYER_CLIENTS = _str("LYRA_YT_PLAYER_CLIENTS")   # vide = le choix de yt-dlp, qui suit YouTube
SOUNDCLOUD_TRIES = _int("LYRA_SOUNDCLOUD_TRIES", 5, 1)
CONFIDENCE = _int("LYRA_CONFIDENCE", 88, 0, 100)
TITLE_FLOOR = _int("LYRA_TITLE_FLOOR", 70, 0, 100)
PENDING_DAYS = _int("LYRA_PENDING_DAYS", 7, 1)
SHAZAM_FIRST = _bool("LYRA_SHAZAM_FIRST", True)
DEMUCS = _bool("LYRA_DEMUCS", True)
COMPARE = _bool("LYRA_COMPARE", True)            # versions.py : remix, slowed…
LYRICS = _bool("LYRA_LYRICS", True)
ARTIST_COUNTRIES = _bool("LYRA_ARTIST_COUNTRIES", True)   # carte des statistiques
LISTENBRAINZ_USER = _str("LYRA_LISTENBRAINZ_USER")

# --- Demandes et playlists ---------------------------------------------------
PREVIEW_SECONDS = _int("LYRA_PREVIEW_SECONDS", 30, 5)
ARTIST_MAX = _int("LYRA_ARTIST_MAX", 100, 1)
SPOTIFY_MAX = _int("LYRA_SPOTIFY_MAX", 50, 1)
PLAYLIST_NAME = _str("LYRA_PLAYLIST_NAME", "My requests" if LANGUAGE == "en" else "Mes demandes")
PLAYLIST_MAX = _int("LYRA_PLAYLIST_MAX", 100, 1)
PLAYLIST_SYNC_MAX = _int("LYRA_PLAYLIST_SYNC_MAX", 30, 1)
DISCOVER_WEEKLY = _int("LYRA_DISCOVER_WEEKLY", 15, 1)
DISCOVER_KEEP_DAYS = _int("LYRA_DISCOVER_KEEP_DAYS", 28, 7)
HOLIDAY_OWNER = _str("LYRA_HOLIDAY_OWNER").lower()
NIGHT_HOUR = _int("LYRA_NIGHT_HOUR", 5, 0, 23)
TIMEZONE = _str("LYRA_TIMEZONE")                     # vide = fuseau du système


def timezone():
    """Fuseau des tâches de nuit (None = celui du système)."""
    if not TIMEZONE:
        return None
    from zoneinfo import ZoneInfo
    return ZoneInfo(TIMEZONE)


def fixed(key):
    """Réglage imposé par une variable d'environnement : le fichier n'y peut rien."""
    return bool(os.environ.get(key))


def save(values):
    """Écrit des réglages dans le fichier, sans toucher aux autres lignes ni aux
    commentaires. Ils sont lus au prochain démarrage."""
    for key, value in values.items():
        if "\n" in value or "\r" in value or "\0" in value:
            raise ValueError(f"{key} : retour à la ligne interdit")
    text = CONFIG_FILE.read_text(encoding="utf-8") if CONFIG_FILE.exists() else ""
    text = text.removeprefix("\ufeff").removesuffix("\n")
    lines = text.split("\n") if text else []
    left = dict(values)
    out = []
    for line in lines:
        m = re.match(r"\s*#?\s*(LYRA_\w+)\s*=", line)
        active = m and not line.lstrip().startswith("#")
        if m and m[1] in left:
            out.append(f'{m[1]}="{left.pop(m[1])}"')
        elif not (active and m[1] in values):            # doublon d'une ligne déjà écrite
            out.append(line)
    out += [f'{key}="{value}"' for key, value in left.items()]
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_FILE.with_name(CONFIG_FILE.name + ".tmp")
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w",
              encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    tmp.replace(CONFIG_FILE)
    _FILE.update(values)


def can_save():
    """Le fichier de réglages peut-il être écrit ?"""
    try:
        CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        return False
    return _writable(CONFIG_FILE.parent)


def needs_setup():
    """Pas encore de compte Navidrome : l'assistant de démarrage prend la main."""
    return not (NAVIDROME_URL and NAVIDROME_USER and NAVIDROME_PASSWORD)


def _writable(folder):
    try:
        with tempfile.TemporaryFile(dir=folder):
            return True
    except OSError:
        return False


def music_problems(folder):
    if not folder.is_absolute() or not folder.is_dir():
        return [f"Le dossier de musique {folder} n'existe pas (LYRA_MUSIC_DIR)."]
    if not _writable(folder):
        return [f"Lyrathek n'a pas le droit d'écrire dans le dossier de musique {folder}."]
    return []


def problems(setup=False):
    """Ce qui empêche Lyrathek de démarrer, en phrases claires (liste vide = tout va bien).
    `setup` : avant l'assistant de démarrage, qui demandera le reste."""
    out = []
    if setup:
        if not can_save():
            out.append(f"Lyrathek n'a pas le droit d'écrire son fichier de réglages {CONFIG_FILE}. "
                       "Choisis un autre emplacement avec la variable LYRA_CONFIG.")
    else:
        for key, value in (("LYRA_NAVIDROME_URL", NAVIDROME_URL),
                           ("LYRA_NAVIDROME_USER", NAVIDROME_USER),
                           ("LYRA_NAVIDROME_PASSWORD", NAVIDROME_PASSWORD)):
            if not value:
                out.append(f"{key} n'est pas rempli.")
        if NAVIDROME_URL and not NAVIDROME_URL.startswith(("http://", "https://")):
            out.append("LYRA_NAVIDROME_URL doit commencer par http:// ou https://.")
        if not MUSIC_SEEN.exists():         # sinon : débranché, le site démarre et le dit
            out += music_problems(MUSIC_DIR)
    for folder in (DATA_DIR, TRASH_DIR, TMP_DIR):
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        if not _writable(folder):
            out.append(f"Lyrathek n'a pas le droit d'écrire dans {folder}.")
    if TRASH_DIR.resolve().is_relative_to(MUSIC_DIR.resolve()):
        out.append("La corbeille (LYRA_TRASH_DIR) ne doit pas être dans le dossier de musique.")
    for tool in (YTDLP, "ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            out.append(f"Le programme {tool} est introuvable.")
    try:
        timezone()
    except Exception:
        out.append(f"LYRA_TIMEZONE={TIMEZONE} est inconnu (exemple : Europe/Paris).")
    return out


def secret():
    """Clé qui signe les connexions : créée au premier démarrage, gardée avec les données."""
    path = DATA_DIR / "secret"
    try:
        value = path.read_text(encoding="ascii").strip()
        if len(value) >= 32:
            return value.encode()
    except FileNotFoundError:
        pass
    value = secrets.token_hex(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write(value)
    tmp.replace(path)
    return value.encode()
