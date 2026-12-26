"""L'historique des ajouts (added.json), et retirer un ajout."""
import secrets
import time

from .. import config
from ..i18n import tr
from . import download, library
from .jsonfile import JsonFile

ADDED_FILE = config.DATA_DIR / "added.json"
ADDED_KEEP = 5000                    # ajouts gardés dans l'historique


_FILE = JsonFile(ADDED_FILE, list)
load_added, save_added = _FILE.load, _FILE.save


def record_added(user, meta, path):
    """`path` : emplacement dans le dossier de musique."""
    with _FILE.edit() as lst:
        lst.append({"id": secrets.token_hex(4), "ts": time.time(), "user": user,
                    "artist": meta.get("artist") or "", "title": meta.get("title") or "",
                    "path": path, "undone": False})
        del lst[:-ADDED_KEEP]


def forget_user(user):
    """Compte supprimé : ses ajouts restent, sans nom."""
    with _FILE.edit() as lst:
        for e in lst:
            if e.get("user") == user:
                e["user"] = None


def ago(ts):
    m = int((time.time() - ts) // 60)
    if m < 1:
        return tr("à l'instant")
    if m < 60:
        return tr("il y a {m} min", m=m)
    h = m // 60
    return tr("il y a {h} h", h=h) if h < 48 else tr("il y a {d} j", d=h // 24)


def do_undo(rid):
    """Retire un ajout de la bibliothèque (corbeille). Renvoie (retiré ?, message)."""
    e = next((x for x in load_added() if x.get("id") == rid and not x.get("undone")), None)
    if not e:
        return False, tr("Déjà retiré ou inconnu.")
    try:
        path = library.find(e["artist"], e["title"], e.get("path"))
        if not path:
            return False, tr("❓ Fichier introuvable (déjà déplacé ou renommé ?). Rien n'a été retiré.")
        library.trash(path)
    except Exception as ex:
        return False, tr("❌ Échec : {why}", why=download.fail_reason(str(ex)))
    with _FILE.edit() as lst:
        for x in lst:
            if x.get("id") == rid:
                x["undone"] = True
    return True, tr("🗑 Retiré : {artist} — {title}\nIl est dans la corbeille, récupérable.",
                    artist=e['artist'], title=e['title'])


def last_added(user, since):
    for e in reversed(load_added()):
        if e.get("ts", 0) < since:
            break
        if e.get("user") == user and not e.get("undone"):
            return e
    return None
