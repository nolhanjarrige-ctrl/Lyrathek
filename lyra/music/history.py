"""L'historique des ajouts (added.json), et retirer un ajout."""
import json
import secrets
import time

from .. import config
from ..i18n import tr
from . import download, library

ADDED_FILE = config.DATA_DIR / "added.json"
ADDED_KEEP = 5000                    # ajouts gardés dans l'historique


def load_added():
    try:
        return json.loads(ADDED_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def save_added(lst):
    try:
        ADDED_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = ADDED_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(lst[-ADDED_KEEP:], ensure_ascii=False, indent=1),
                       encoding="utf-8")
        tmp.replace(ADDED_FILE)
    except Exception as e:
        print(f"[lyra] historique non sauvé : {e}", flush=True)


def record_added(user, meta, path):
    """`path` : emplacement dans le dossier de musique."""
    lst = load_added()
    lst.append({"id": secrets.token_hex(4), "ts": time.time(), "user": user,
                "artist": meta.get("artist") or "", "title": meta.get("title") or "",
                "path": path, "undone": False})
    save_added(lst)


def ago(ts):
    m = int((time.time() - ts) // 60)
    if m < 1:
        return tr("à l'instant")
    if m < 60:
        return tr("il y a {m} min", m=m)
    h = m // 60
    return tr("il y a {h} h", h=h) if h < 48 else tr("il y a {d} j", d=h // 24)


def do_undo(rid):
    """Retire un ajout de la bibliothèque (corbeille). Renvoie le message."""
    lst = load_added()
    e = next((x for x in lst if x.get("id") == rid and not x.get("undone")), None)
    if not e:
        return tr("Déjà retiré ou inconnu.")
    try:
        path = library.find(e["artist"], e["title"], e.get("path"))
        if not path:
            return tr("❓ Fichier introuvable (déjà déplacé ou renommé ?). Rien n'a été retiré.")
        library.trash(path)
        e["undone"] = True
        save_added(lst)
        return tr("🗑 Retiré : {artist} — {title}\nIl est dans la corbeille, récupérable.",
                  artist=e['artist'], title=e['title'])
    except Exception as ex:
        return tr("❌ Échec : {why}", why=download.fail_reason(str(ex)))


def last_added(user, since):
    for e in reversed(load_added()):
        if e.get("ts", 0) < since:
            break
        if e.get("user") == user and not e.get("undone"):
            return e
    return None
