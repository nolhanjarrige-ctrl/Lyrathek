"""Sauvegarde et restauration des données de Lyrathek : comptes liés, demandes, choix
en attente, playlists suivies, invitations. Ni la musique, ni les réglages
(lyra.env), ni la base de Navidrome n'y sont.

Une restauration se fait toujours au démarrage, avant que Lyrathek lise ses données :
restore() vérifie le fichier et le met en place, apply_waiting() l'applique.
"""
import json
import os
import shutil
import sqlite3
import tempfile
import time
import zipfile
from pathlib import Path, PurePosixPath

from . import __version__, config
from .i18n import tr

FOLDER = config.DATA_DIR / "backups"
WAITING = config.DATA_DIR / "restore.zip"
KEEP = 10                            # au-delà, les plus anciennes sont effacées
INFO = "lyra-sauvegarde.json"
MAX_SIZE = 5 * 1024**3               # une fois décompressée
# Propres au moment ou à cette machine : une file d'attente ancienne referait
# des demandes déjà traitées
SKIP = {"setup-code", "navidrome-service.json", "queue.json", "music-seen",
        WAITING.name}
SKIP_DIRS = {"backups", "tmp", "trash", "previews"}


class Bad(ValueError):
    """Ce fichier n'est pas une sauvegarde utilisable."""


def _wanted(rel):
    return (rel.parts[0] not in SKIP_DIRS and rel.name not in SKIP
            and rel.suffix != ".tmp" and not rel.name.endswith(("-wal", "-shm", "-journal")))


def _files():
    for path in sorted(config.DATA_DIR.rglob("*")):
        rel = path.relative_to(config.DATA_DIR)
        if path.is_file() and not path.is_symlink() and _wanted(rel):
            yield path, rel.as_posix()


def _copy_db(src, dst):
    """Copie d'une base même si Lyrathek est en train d'y écrire."""
    a, b = sqlite3.connect(src), sqlite3.connect(dst)
    try:
        a.backup(b)
    finally:
        a.close()
        b.close()


def create(target=None):
    """Écrit une sauvegarde et rend son chemin."""
    if target is None:
        FOLDER.mkdir(mode=0o700, exist_ok=True)
        base = time.strftime("lyra-%Y%m%d-%H%M%S")
        target, n = FOLDER / f"{base}.zip", 1
        while target.exists():
            n += 1
            target = FOLDER / f"{base}-{n}.zip"
    target = Path(target)
    part = target.with_name(target.name + ".tmp")
    try:
        with open(os.open(part, os.O_RDWR | os.O_CREAT | os.O_TRUNC, 0o600), "w+b") as raw, \
                zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(INFO, json.dumps({"lyra": __version__, "date": int(time.time())}))
            for path, name in _files():
                try:
                    if path.suffix == ".db":
                        with tempfile.TemporaryDirectory(dir=config.TMP_DIR) as d:
                            copy = Path(d) / path.name
                            _copy_db(path, copy)
                            z.write(copy, name)
                    else:
                        z.write(path, name)
                except FileNotFoundError:        # choix traité entre-temps
                    continue
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)
    if target.parent == FOLDER:
        for old in listing()[KEEP:]:
            (FOLDER / old["name"]).unlink(missing_ok=True)
    return target


def listing():
    """Les sauvegardes gardées sur ce serveur, la plus récente d'abord."""
    out = []
    if FOLDER.is_dir():
        for p in FOLDER.glob("lyra-*.zip"):
            s = p.stat()
            out.append({"name": p.name, "size": s.st_size, "ts": int(s.st_mtime),
                        "at": s.st_mtime_ns})
    return sorted(out, key=lambda x: x.pop("at"), reverse=True)


def check(path):
    """Refuse tout ce qui n'est pas une sauvegarde de Lyrathek, entière et sans piège."""
    try:
        with zipfile.ZipFile(path) as z:
            names = [i for i in z.infolist() if not i.is_dir()]
            if INFO not in z.namelist():
                raise Bad(tr("Ce fichier n'est pas une sauvegarde de Lyrathek."))
            for i in names:
                rel = PurePosixPath(i.filename)
                if (rel.is_absolute() or ".." in rel.parts or "\\" in i.filename
                        or (i.external_attr >> 16) & 0o170000 == 0o120000
                        or not (i.filename == INFO or _wanted(rel))):
                    raise Bad(tr("Ce fichier n'est pas une sauvegarde de Lyrathek."))
            if sum(i.file_size for i in names) > MAX_SIZE:
                raise Bad(tr("Cette sauvegarde est trop grosse."))
            if z.testzip():
                raise Bad(tr("Cette sauvegarde est abîmée."))
            for name in z.namelist():
                if name.endswith(".json"):
                    json.loads(z.read(name))
    except (Bad, FileNotFoundError, PermissionError):
        raise
    except (zipfile.BadZipFile, OSError, ValueError, RuntimeError, NotImplementedError) as e:
        raise Bad(tr("Cette sauvegarde est abîmée.")) from e


def restore(path):
    """Prépare une restauration : elle a lieu au prochain démarrage de Lyrathek."""
    check(path)
    tmp = WAITING.with_suffix(".tmp")
    shutil.copyfile(path, tmp)
    tmp.chmod(0o600)
    tmp.replace(WAITING)


def apply_waiting():
    """Au démarrage : remplace les données par celles de la sauvegarde choisie.
    Les données remplacées sont d'abord sauvegardées à leur tour."""
    if not WAITING.exists():
        return False
    config.TMP_DIR.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="restore_", dir=config.TMP_DIR))
    try:
        check(WAITING)
        with zipfile.ZipFile(WAITING) as z:
            z.extractall(work)
        (work / INFO).unlink()
        kept = create()
        for path, _name in list(_files()):
            path.unlink()
        for side in ("-wal", "-shm", "-journal"):
            for p in config.DATA_DIR.glob(f"*.db{side}"):
                p.unlink()
        for src in sorted(work.rglob("*")):
            if src.is_file():
                dst = config.DATA_DIR / src.relative_to(work)
                dst.parent.mkdir(parents=True, exist_ok=True)
                src.chmod(0o600)
                shutil.move(src, dst)
        (config.DATA_DIR / "queue.json").unlink(missing_ok=True)
        print(f"[sauvegarde] données restaurées ; les précédentes sont dans {kept}", flush=True)
        done = True
    except (Bad, OSError, sqlite3.Error) as e:
        print(f"[sauvegarde] restauration impossible : {e}", flush=True)
        done = False
    finally:
        shutil.rmtree(work, ignore_errors=True)
    WAITING.unlink(missing_ok=True)
    return done
