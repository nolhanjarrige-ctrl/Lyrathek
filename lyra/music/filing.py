"""Ranger un fichier tagué ; télécharger puis ranger un morceau déjà identifié."""
import tempfile
from pathlib import Path

from .. import config
from . import download, history, library, pace, tags


def store(user, path, meta):
    """Range le fichier tagué et note l'ajout. Renvoie False si ce morceau était
    déjà dans la bibliothèque (rien n'est ajouté ni noté)."""
    dest, new = library.add(path, meta.get("artist"), meta.get("title"),
                            (meta.get("album") or "").strip() or None, meta.get("albumartist"))
    if new:
        history.record_added(user, meta, library.relative(dest), library.sound_print(dest))
    return new


def flat(c):
    """Candidat sans sa liste « candidates », qui le contient lui-même."""
    return {k: v for k, v in (c or {}).items() if k != "candidates"}


def fetch_candidate(user, c, local=None):
    """Télécharge un candidat connu (ou reprend son fichier `local`), le tague et
    le range. Renvoie False s'il était déjà dans la bibliothèque."""
    meta = {**flat(c), "conf": 100}
    if local and Path(local).exists():
        tags.finalize(Path(local), meta, user)
        return store(user, Path(local), meta)
    specs = [c["url"]] if c.get("url") else []          # vidéo d'une chaîne YouTube
    if c.get("videoId") and not c.get("url"):
        specs.append(f"https://music.youtube.com/watch?v={c['videoId']}")
    lab = f"{c.get('artist') or ''} {c.get('title') or ''}".strip()
    if lab:
        specs += [f"ytsearch1:{lab}", f"scsearch{config.SOUNDCLOUD_TRIES}:{lab}"]
    pace.take(user)
    with tempfile.TemporaryDirectory(dir=config.TMP_DIR) as tmp:
        mp3 = download.download_audio(specs, tmp)
        tags.finalize(mp3, meta, user)
        return store(user, mp3, meta)
