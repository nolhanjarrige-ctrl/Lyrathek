"""La bibliothèque : ranger un morceau, le retrouver, le mettre à la corbeille.

Un morceau téléchargé et tagué est rangé tout de suite dans
<musique>/Artiste/Album/Artiste - Titre.mp3. Les paroles synchronisées et la
relecture par Navidrome suivent en arrière-plan, pour ne pas ralentir la file.
"""
import os
import queue
import re
import secrets
import shutil
import stat
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from mutagen import File as MutagenFile

from .. import config, navidrome
from . import lyrics
from .smart_search import by_artist, main_artist, norm

AUDIO_EXT = {".mp3", ".m4a", ".aac", ".opus", ".ogg", ".flac", ".webm", ".wav"}
SCAN_EVERY = 60                     # s : pendant un gros lot, une relecture par minute

_LOCK = threading.Lock()            # un seul rangement à la fois
_JOBS = queue.Queue()               # morceaux rangés (None = relecture seule)


def safe_name(text, limit=180):
    """Nom de fichier ou de dossier sûr : ni séparateur, ni « .. », ni nom caché,
    et pas plus de `limit` octets (les disques en acceptent 255)."""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text or "").strip().lstrip(".").rstrip(". ")
    s = s.encode("utf-8")[:limit].decode("utf-8", "ignore").strip()
    return s or "Inconnu"


def file_stem(artist, title):
    return safe_name(f"{artist} - {title}" if artist else title)


def _seconds(path):
    try:
        return int(MutagenFile(str(path)).info.length)
    except Exception:
        return 0


def _same_track(a, b):
    """Même durée à 2 s près : le même morceau, demandé deux fois."""
    da, db = _seconds(a), _seconds(b)
    return da > 0 and db > 0 and abs(da - db) <= 2


def _prune(folder):
    """Retire les dossiers devenus vides, sans jamais toucher à la racine."""
    root = config.MUSIC_DIR.resolve()
    folder = folder.resolve()
    while folder != root and folder.is_relative_to(root):
        try:
            folder.rmdir()
        except OSError:
            return
        folder = folder.parent


def _filled():
    try:
        with os.scandir(config.MUSIC_DIR) as entries:
            return any(not e.name.startswith(".") and e.name != "lost+found" for e in entries)
    except OSError:
        return False


def missing():
    """Le disque ou le NAS de la musique est-il débranché ? Son dossier reste souvent
    là, mais vide : y ranger un morceau remplirait le disque du système."""
    return not config.MUSIC_DIR.is_dir() or (config.MUSIC_SEEN.exists() and not _filled())


def sound_print(path):
    """L'empreinte du son seul : la même après un changement de nom, de dossier, de tags ou de
    pochette. None si le fichier est illisible."""
    try:
        p = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0", "-c", "copy", "-f", "md5", "-"],
                           capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.fullmatch(r"MD5=(\w{32})", p.stdout.strip())
    return f"{m[1]}:{_seconds(path)}" if m and p.returncode == 0 else None


def add(src, artist, title, album=None, albumartist=None):
    """Range le fichier `src` (déjà tagué) chez l'artiste de l'album. Renvoie (chemin, nouveau) :
    nouveau=False si le même morceau était déjà à cette place."""
    src = Path(src)
    if missing():
        raise RuntimeError("dossier de musique introuvable (disque débranché ?)")
    folder = config.MUSIC_DIR / safe_name(albumartist or artist) / safe_name(album or title)
    stem = file_stem(artist, title)
    with _LOCK:
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / f"{stem}{src.suffix}"
        n = 0
        while dest.exists():
            if _same_track(src, dest):
                src.unlink()
                return dest, False
            n += 1
            dest = folder / f"{stem} ({n}){src.suffix}"
        # Copie sous un nom caché puis renommage : Navidrome ne voit jamais un
        # fichier à moitié écrit, même quand la musique est sur un autre disque.
        part = folder / f".{secrets.token_hex(6)}.part"
        try:
            shutil.copyfile(src, part)
            os.replace(part, dest)
        except OSError:
            part.unlink(missing_ok=True)
            _prune(folder)
            raise
        src.unlink()
        config.MUSIC_SEEN.touch()
    _JOBS.put(dest)
    return dest, True


def rewrite(path, change):
    """Modifie les tags d'un morceau sans jamais risquer l'original : `change` travaille sur une copie,
    qui ne prend sa place que si le son y est resté le même."""
    before = sound_print(path)
    with tempfile.TemporaryDirectory(dir=config.TMP_DIR) as tmp:
        copy = Path(tmp) / f"copie{path.suffix.lower()}"
        shutil.copyfile(path, copy)
        change(copy)
        if not before or sound_print(copy) != before:
            raise RuntimeError(f"le son a changé, tags non écrits : {path.name}")
        part = path.with_name(f".{secrets.token_hex(6)}.part")
        with _LOCK:
            try:
                shutil.copyfile(copy, part)
                owner = path.stat()
                shutil.copymode(path, part)
                if (owner.st_uid, owner.st_gid) != (part.stat().st_uid, part.stat().st_gid):
                    try:
                        os.chown(part, owner.st_uid, owner.st_gid)
                    except OSError:
                        pass                     # permis seulement à root : le fichier reste à Lyrathek
                os.replace(part, path)
            except OSError:
                part.unlink(missing_ok=True)
                raise


def relative(path):
    return str(Path(path).relative_to(config.MUSIC_DIR))


def _titles(stem, want_a):
    """Titres (normalisés) qu'un nom de fichier peut vouloir dire : « 01 - Artiste - Titre »,
    « 1-03 Titre » (disque et piste),
    « Artiste - Titre », « 01 Titre » ou « Titre »."""
    out = {norm(stem)}
    # « 99 Problems » n'est pas la piste 99 : un numéro sans séparateur doit commencer par 0
    rest = re.sub(r"^(?:\d{1,2}-\d{2,3}[\s.]+|\d{1,3}(?:\s*[.)_]\s*|\s+-\s+)|0\d\s+)(?=\S)", "", stem)
    out.add(norm(rest))
    head, dash, tail = rest.partition(" - ")
    if dash and want_a and by_artist(want_a, head):
        out.add(norm(tail))
    return out


def find(artist, title, rel=None, sound=None):
    """Chemin d'un morceau de la bibliothèque, ou None. `rel` : où il avait été rangé ; `sound` :
    son empreinte (sound_print), qui le retrouve même renommé et retagué. Sinon on le cherche par
    son nom, puis par ses tags."""
    root = config.MUSIC_DIR.resolve()
    here = None
    if rel:
        p = (root / rel).resolve()
        here = p if p.is_relative_to(root) and p.is_file() else None
    named = here or _by_name(root, artist, title, rel)
    if named and (not sound or sound_print(named) == sound):
        return named
    # Le nom ne mène à rien, ou à un autre son : on ouvre les fichiers
    return _by_content(root, artist, title, sound) or named


def songs():
    """Tous les morceaux de la bibliothèque."""
    return _songs(config.MUSIC_DIR)


def _songs(root):
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in files:
            if Path(name).suffix.lower() in AUDIO_EXT and not name.startswith("."):
                yield Path(folder) / name


def _by_content(root, artist, title, sound):
    """Le fichier qui a ce son ; à défaut, celui dont les tags sont ce titre et cet artiste exacts."""
    seconds = int(sound.split(":")[1]) if sound else None
    want_t, want_a, tagged = norm(title), main_artist(artist or ""), None
    for p in _songs(root):
        try:
            audio = MutagenFile(str(p), easy=True)
            length = int(audio.info.length)
        except Exception:
            continue
        if sound and abs(length - seconds) <= 1 and sound_print(p) == sound:
            return p
        tags = audio.tags or {}
        name, by = (str((tags.get(k) or [""])[0]) for k in ("title", "artist"))
        if want_t and want_a and norm(name) == want_t and by_artist(want_a, by):
            tagged = tagged or p
    return tagged


def _by_name(root, artist, title, rel):
    """Le même nom de fichier, ou ce titre exact, ET l'artiste dans le chemin. Un titre qui
    ressemble ne suffit pas : « Retirer » enlèverait le morceau d'un autre."""
    if not norm(title):
        return None
    want_t, want_a = norm(safe_name(title)), main_artist(safe_name(artist) if artist else "")
    same = Path(rel).stem if rel else None
    best, best_ts = None, -1.0
    for folder, _dirs, files in os.walk(root):
        for name in files:
            p = Path(folder) / name
            if p.suffix.lower() not in AUDIO_EXT or (p.stem != same and want_t not in _titles(p.stem, want_a)):
                continue
            if not by_artist(want_a, str(p.relative_to(root)).replace(os.sep, " ")):
                continue
            ts = p.stat().st_mtime
            if ts > best_ts:
                best, best_ts = p, ts
    return best


def trash(path):
    """Déplace un morceau (et ses paroles) dans la corbeille, au même
    emplacement Artiste/Album. Renvoie son chemin dans la corbeille."""
    path = Path(path).resolve()
    rel = path.relative_to(config.MUSIC_DIR.resolve())
    with _LOCK:
        dest = config.TRASH_DIR / rel
        if dest.exists():
            dest = dest.with_name(f"{time.strftime('%Y%m%d-%H%M%S')} "
                                  f"{secrets.token_hex(2)} {rel.name}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        lrc = path.with_suffix(".lrc")
        shutil.move(str(path), str(dest))
        if lrc.exists():
            shutil.move(str(lrc), str(dest.with_suffix(".lrc")))
        _prune(path.parent)
        if not _filled():               # vidée ici même : rien n'est débranché
            config.MUSIC_SEEN.unlink(missing_ok=True)
    _JOBS.put(None)
    return dest


def _add_lyrics(path):
    lrc = path.with_suffix(".lrc")
    if not config.LYRICS or lrc.exists():
        return
    text, _kind = lyrics.fetch_synced(*lyrics.read_meta(path))
    if text and path.exists():
        lrc.write_text(text, encoding="utf-8")
        print(f"[rangement] paroles ajoutées : {path.name}", flush=True)


def _finisher():
    last_scan = 0.0
    while True:
        path = _JOBS.get()
        if path is not None:
            try:
                _add_lyrics(path)
            except Exception as e:
                print(f"[rangement] paroles de {path.name} : {e}", flush=True)
        # Tout est prêt, ou le lot dure : Navidrome relit la bibliothèque
        if _JOBS.empty() or time.time() - last_scan > SCAN_EVERY:
            last_scan = time.time()
            try:
                navidrome.start_scan()
            except Exception as e:
                print(f"[rangement] relecture par Navidrome impossible : {e}", flush=True)


def start():
    if _filled():
        config.MUSIC_SEEN.touch()
    try:
        if config.MUSIC_DIR.stat().st_mode & stat.S_IWGRP:
            os.umask(0o002)             # dossier partagé par un groupe : il le reste
    except OSError:
        pass
    threading.Thread(target=_finisher, daemon=True).start()
