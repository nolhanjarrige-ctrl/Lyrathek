"""Deviner le style d'un son (funk, phonk, techno…), pour mieux chercher un remix que Shazam ignore.

Le modèle, CLAP, écoute sur ce serveur : aucun son n'en sort. Il est lourd et rarement utile sans
téléchargements, donc absent au départ : l'administrateur l'installe depuis l'Admin. L'écoute se fait
dans un programme à part (style_ear.py), avec un classement appris par tools/learn_styles.py.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

from .. import config
from ..i18n import tr
from . import download, style_ear

FOLDER = config.DATA_DIR / "style"
READY = FOLDER / "ready.json"
MODEL = {"url": "https://huggingface.co/Xenova/larger_clap_general/resolve/"
                "d78c3994912c441f0151a5cc44d86f6b7bf4c861/onnx/audio_model_quantized.onnx",
         "sha256": "320b831d0043d36aa8cfad0f36b64b7c597fa9ff01a5a9b505e37632923cf9ac", "size": 78155433}
RUNTIME = ["onnxruntime==1.32.0", "numpy>=2,<3"]
DISK = 400 * 1024**2                 # place libre demandée pour installer
MEMORY = 400 * 1024**2               # mémoire libre demandée pour écouter
SURE = 0.2                           # probabilité, au moins, pour chercher avec ce style
STYLES = 2                           # au plus, par son

_LOCK = threading.Lock()             # une seule installation ou écoute à la fois
_state = {"step": "", "done": 0, "error": ""}


def _version():
    """Ce qui doit être réinstallé quand cela change : le modèle, le moteur, ou Python."""
    return {"model": MODEL["sha256"], "runtime": RUNTIME, "python": list(sys.version_info[:2])}


def _installed():
    try:
        return json.loads(READY.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def on():
    return _installed() == _version()


def view():
    return {"on": on(), "step": _state["step"], "done": _state["done"], "error": _state["error"]}


def free_memory():
    """La mémoire libre, en octets : celle du système, ou du conteneur s'il a sa propre limite."""
    free = []
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                free.append(int(line.split()[1]) * 1024)
        group = Path("/sys/fs/cgroup")
        limit = (group / "memory.max").read_text().strip()
        if limit != "max":
            used = int((group / "memory.current").read_text())
            cache = next(int(x.split()[1]) for x in (group / "memory.stat").read_text().splitlines()
                         if x.startswith("inactive_file "))
            free.append(int(limit) - used + cache)
    except (OSError, ValueError, StopIteration):
        pass
    return min(free, default=None)


# --- Écouter -----------------------------------------------------------------------
def _listen(path):
    p = download.run([sys.executable, "-m", "lyra.music.style_ear", str(FOLDER), str(path)], timeout=90)
    if p.returncode:
        raise RuntimeError((p.stderr or f"arrêt {p.returncode}").strip()[-200:])
    return json.loads(p.stdout)


def words(path):
    """Les mots à ajouter à une recherche de remix, d'après le son. Vide si rien n'est assez sûr."""
    if not on():
        return []
    free = free_memory()
    if free is not None and free < MEMORY:
        print(f"[style] pas assez de mémoire libre : {free >> 20} Mo", flush=True)
        return []
    try:
        with _LOCK:
            heard = _listen(path)
    except Exception as e:
        print(f"[style] {e}", flush=True)
        return []
    best = [(s, p) for s, p in heard.items() if p >= SURE][:STYLES]
    print("[style] " + (", ".join(f"{s} {p:.0%}" for s, p in best) or "aucun style net"), flush=True)
    known = json.loads(style_ear.STYLES.read_text(encoding="utf-8"))["styles"]
    return [known[s] for s, _p in best if known.get(s)]


# --- Installer ---------------------------------------------------------------------
def install():
    """Lance l'installation dans un fil à part ; view() en donne l'avancée."""
    if shutil.disk_usage(config.DATA_DIR).free < DISK:
        raise ValueError(tr("Il faut {n} Mo libres sur le disque.", n=DISK >> 20))
    if not _LOCK.acquire(blocking=False):
        raise ValueError(tr("Déjà en cours. Réessaie dans un instant."))
    _state.update(step="runtime", done=0, error="")
    threading.Thread(target=_install, daemon=True).start()


def _install():
    before = _installed()
    try:
        remove()
        FOLDER.mkdir()
        _runtime()
        _state.update(step="model")
        _model()
        _state.update(step="check")
        _check()
        READY.write_text(json.dumps(_version()), encoding="utf-8")
        print("[style] reconnaissance du style installée", flush=True)
    except Exception as e:
        print(f"[style] installation : {e}", flush=True)
        _state["error"] = str(e)[-200:]
        remove()
        if before:                           # mise à jour ratée : refresh() réessaiera la nuit suivante
            FOLDER.mkdir()
            READY.write_text(json.dumps({**before, "model": ""}), encoding="utf-8")
    finally:
        _state.update(step="", done=0)
        _LOCK.release()


def _runtime():
    p = download.run([sys.executable, "-m", "pip", "install", "--target", str(FOLDER / "lib"), "--only-binary", ":all:",
                      "--no-deps", "--no-cache-dir", "--no-compile", "--disable-pip-version-check", "-q", *RUNTIME],
                     timeout=900)
    if p.returncode:
        raise RuntimeError(p.stderr.strip() or "pip")


def _model():
    part, digest, size = FOLDER / "model.part", hashlib.sha256(), 0
    request = urllib.request.Request(MODEL["url"], headers={"User-Agent": "Lyrathek"})
    with urllib.request.urlopen(request, timeout=60) as r, part.open("wb") as f:
        while (data := r.read(1 << 20)) and size <= MODEL["size"]:
            f.write(data)
            digest.update(data)
            size += len(data)
            _state["done"] = min(100, 100 * size // MODEL["size"])
    if digest.hexdigest() != MODEL["sha256"]:
        raise RuntimeError(tr("fichier reçu incomplet ou modifié"))
    os.replace(part, FOLDER / "model.onnx")


def _check():
    """Une vraie écoute, pour ne dire « activé » que si ce serveur en est capable."""
    sound = FOLDER / "essai.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "anoisesrc=d=12:c=pink:a=0.3", str(sound)],
                   check=True, timeout=30)
    if not _listen(sound):
        raise RuntimeError("aucune réponse du modèle")
    sound.unlink()


def remove():
    READY.unlink(missing_ok=True)            # d'abord : plus personne ne s'en sert
    shutil.rmtree(FOLDER, ignore_errors=True)


def turn_off():
    if not _LOCK.acquire(blocking=False):
        raise ValueError(tr("Déjà en cours. Réessaie dans un instant."))
    try:
        remove()
    finally:
        _LOCK.release()


def refresh():
    """La nuit : réinstalle si une mise à jour a changé Python, le moteur ou le modèle."""
    if _installed() and not on():
        install()
