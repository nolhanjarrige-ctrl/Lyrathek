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
# Pendant une restauration, sur le même disque que les données : celles qui arrivent, celles d'avant
NEW, OLD = config.DATA_DIR / "restore.new", config.DATA_DIR / "restore.old"
KEEP = 10                            # au-delà, les plus anciennes sont effacées
INFO = "lyra-sauvegarde.json"
MAX_SIZE = 5 * 1024**3               # une fois décompressée
# Propres au moment ou à cette machine : une file d'attente ancienne referait
# des demandes déjà traitées
SKIP = {"setup-code", "navidrome-service.json", "queue.json", "music-seen", "retag.json",
        WAITING.name}
SKIP_DIRS = {"backups", "tmp", "trash", "previews", "style", NEW.name, OLD.name}


class Bad(ValueError):
    """Ce fichier n'est pas une sauvegarde utilisable."""


def _wanted(rel):
    return (rel.parts[0] not in SKIP_DIRS and rel.name not in SKIP
            and rel.suffix != ".tmp" and not rel.name.endswith(("-wal", "-shm", "-journal")))


def _files():
    for path in sorted(config.DATA_DIR.rglob("*")):
        rel = path.relative_to(config.DATA_DIR)
        # « secret » (la clé qui signe les sessions) ne quitte jamais la machine : une
        # sauvegarde ne doit pas l'emporter, ni une restauration l'imposer (sinon une
        # archive étrangère installerait une clé connue et laisserait forger les cookies).
        if path.is_file() and not path.is_symlink() and _wanted(rel) and rel.name != "secret":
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
            z.close()
            raw.flush()
            os.fsync(raw.fileno())
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)
    if target.parent == FOLDER:
        daily = [x["name"] for x in listing() if x["name"].startswith("lyra-")]
        for name in daily[KEEP:]:
            (FOLDER / name).unlink(missing_ok=True)
    return target


def listing():
    """Les sauvegardes gardées sur ce serveur, la plus récente d'abord. « lyra-… » : celles de
    chaque nuit. « avant-… » : celle de la dernière mise à jour, gardée pour « lyra rollback »."""
    out = []
    if FOLDER.is_dir():
        for p in (*FOLDER.glob("lyra-*.zip"), *FOLDER.glob("avant-*.zip")):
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
    try:
        shutil.copyfile(path, tmp)
        tmp.chmod(0o600)
        tmp.replace(WAITING)
    finally:
        tmp.unlink(missing_ok=True)              # disque plein


def _merge_gone(new):
    """Un compte supprimé depuis cette sauvegarde le reste : ses anciennes connexions, son jeton,
    sa clé de raccourci et ce qu'il suivait ne doivent pas revenir avec elle. Un compte seulement
    déconnecté (« kept », voir accounts.close_removed) retrouve ses données, pas ses connexions."""
    def read(path):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):  # abîmé : c'est peut-être pour cela qu'on restaure
            return {}
        return data if isinstance(data, dict) else {}

    def write(name, data):
        (new / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    gone = read(new / "gone.json")
    since = {user: x for user, x in read(config.DATA_DIR / "gone.json").items()
             if x["ts"] > (gone.get(user) or {"ts": 0})["ts"]}
    if not since:
        return
    write("gone.json", {**gone, **since})
    erased = {user for user, x in since.items() if not x.get("kept")}
    # compte -> valeur, sauf les suivis (id -> {user, …}) et d'anciennes clés (clé -> compte)
    for name in ("tokens.json", "keys.json", "prefs.json", "autopl.json", "discover.json",
                 "feed.json", "followed.json", "artists.json"):
        out = since if name in ("tokens.json", "keys.json") else erased
        if out and (new / name).exists():
            write(name, {k: v for k, v in read(new / name).items() if k not in out
                         and (v.get("user") if isinstance(v, dict) else str(v)) not in out})


def _swap(new, old):
    """Échange les données avec celles de `new`. Tout est déjà sur le même disque : il ne reste
    que des changements de nom. Au moindre échec, les anciennes reprennent leur place."""
    moved = []                                   # (avant, après), dans l'ordre

    def move(src, dst):
        dst.parent.mkdir(parents=True, exist_ok=True)
        src.replace(dst)
        moved.append((src, dst))

    try:
        live = [path for path, _name in _files()]
        live += [p for side in ("-wal", "-shm", "-journal") for p in config.DATA_DIR.glob(f"*.db{side}")]
        live += [p for p in [config.DATA_DIR / "queue.json"] if p.exists()]
        for path in live:
            move(path, old / path.relative_to(config.DATA_DIR))
        for path in sorted(p for p in new.rglob("*") if p.is_file()):
            move(path, config.DATA_DIR / path.relative_to(new))
    except OSError:
        try:
            for src, dst in reversed(moved):
                dst.replace(src)
        except OSError as e:                     # ne pas démarrer à moitié : _undo_cut reprendra ici
            raise RuntimeError(f"données d'avant restées dans {old} : {e}") from e
        raise


def _undo_cut():
    """Un arrêt brutal pendant _swap : remettre les anciennes données, puis tout refaire."""
    if WAITING.exists() and OLD.is_dir():
        for path in sorted(p for p in OLD.rglob("*") if p.is_file()):
            dst = config.DATA_DIR / path.relative_to(OLD)
            dst.parent.mkdir(parents=True, exist_ok=True)
            path.replace(dst)
    for folder in (NEW, OLD):
        shutil.rmtree(folder, ignore_errors=True)


def apply_waiting():
    """Au démarrage : remplace les données par celles de la sauvegarde choisie.
    Les données remplacées sont d'abord sauvegardées à leur tour."""
    if not WAITING.exists():
        if NEW.exists() or OLD.exists():
            _undo_cut()
        return False
    config.TMP_DIR.mkdir(parents=True, exist_ok=True)
    _undo_cut()
    try:
        check(WAITING)
        NEW.mkdir(mode=0o700)
        with zipfile.ZipFile(WAITING) as z:
            z.extractall(NEW)
        (NEW / INFO).unlink()
        (NEW / "secret").unlink(missing_ok=True)   # une vieille sauvegarde a pu l'inclure : on garde la clé locale
        for path in NEW.rglob("*"):
            if path.is_file():
                path.chmod(0o600)
        _merge_gone(NEW)
        kept = create()
        OLD.mkdir(mode=0o700)
        _swap(NEW, OLD)
        print(f"[sauvegarde] données restaurées ; les précédentes sont dans {kept}", flush=True)
        done = True
    except (OSError, ValueError, KeyError, TypeError, AttributeError, sqlite3.Error) as e:
        print(f"[sauvegarde] restauration impossible, les données n'ont pas changé : {e}", flush=True)
        done = False
    WAITING.unlink(missing_ok=True)              # avant OLD : voir _undo_cut
    for folder in (NEW, OLD):
        shutil.rmtree(folder, ignore_errors=True)
    return done
