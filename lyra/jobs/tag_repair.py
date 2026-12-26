"""Réparer les tags de la bibliothèque, depuis l'Admin : analyser, montrer, puis écrire ce qui est coché.

L'analyse ne modifie rien. Un morceau réparé reste à sa place, sous le même nom de fichier : Navidrome
garde ainsi ses favoris, ses écoutes et ses playlists. Les anciennes valeurs sont notées, pour annuler.
Tout se fait dans un fil à part : une analyse peut durer une heure sans retarder les demandes.
"""
import secrets
import threading
import time
import traceback

from .. import config, navidrome
from ..i18n import tr
from ..music import details, library, sources, tags
from .store import REPAIR

PAGE = 50
SAVE_EVERY = 10                      # s entre deux écritures du fichier, gros pour une grande bibliothèque
GAP = 0.4                            # s entre deux recherches chez Deezer
FILL = ("albumartist", "artists", "date", "genre", "tracknumber", "discnumber", "isrc")
WORKING = ("scan", "apply", "undo")

_STOP = threading.Event()
_START = threading.Lock()


def propose(path):
    """{"old", "new", "cover"} : ce qu'on changerait dans ce fichier, ou None s'il est bien tagué.
    Un titre est nettoyé ; pour le reste, seulement ce qui manque."""
    have = tags.read(path)
    first = {k: (have.get(k) or [""])[0].strip() for k in ("title", "artist", "album")}
    want = dict(first)
    if not (want["title"] and want["artist"]):
        artist, title = sources.from_file_name(path.stem)
        want["title"], want["artist"] = want["title"] or title or "", want["artist"] or artist or ""
    if not (want["title"] and want["artist"]):
        return None                              # de qui, de quoi ? on ne devine pas
    tags.clean(want)
    if first["album"] == first["title"]:         # un single : l'album porte le nom du titre
        want["album"] = want["title"]
    cover = not tags.has_cover(path)
    empty = [k for k in FILL if not have.get(k)]
    more = {}
    if {"date", "genre", "albumartist"} & set(empty):
        more = details.look({**want, "album": want["album"] or None}, itunes=False)
        time.sleep(GAP)
    if len(have.get("artist") or []) > 1:        # déjà un par un
        want["artist"] = first["artist"]
        more["artists"] = have["artist"]
    if have.get("compilation"):                  # l'album de plusieurs artistes le reste
        more.pop("albumartist", None)
    if more.get("artists") == [want["artist"]]:
        more.pop("artists")                      # un seul artiste : ARTIST le dit déjà
    new = {k: v for k, v in want.items() if v and v != first[k]}
    if not first["album"] and more.get("album"):
        new["album"] = more["album"]
    new.update({k: more[k] for k in empty if more.get(k)})
    if not new and not cover:
        return None
    new = {k: v if isinstance(v, list) else [v] for k, v in new.items()}
    return {"old": {k: have.get(k) or [] for k in new}, "new": new, "cover": cover,
            "title": first["title"] or path.stem, "artist": first["artist"], "names": want}


def _scan():
    songs = sorted(library.songs())
    REPAIR.data["total"] = len(songs)
    # Ce qui est déjà réparé reste noté : on peut encore l'annuler
    found = REPAIR.data["items"] = [i for i in REPAIR.data.get("items") or [] if i.get("state") == "done"]
    for n, path in enumerate(songs, 1):
        if _STOP.is_set():
            break
        try:
            got = propose(path)
        except Exception as e:
            print(f"[tags] {path.name} : {e}", flush=True)
            got = None
        if got:
            found.append({"id": secrets.token_hex(4), "path": library.relative(path), **got})
        _progress(n)


def _progress(n):
    REPAIR.data["done"] = n
    if time.time() - (REPAIR.data.get("ts") or 0) > SAVE_EVERY:
        REPAIR.data["ts"] = time.time()
        _save()


def _save():
    with REPAIR.lock:
        REPAIR.save()


def _each(items, what, state):
    """Fait `what` sur chaque morceau, et note le résultat."""
    REPAIR.data["total"] = len(items)
    for n, it in enumerate(items, 1):
        if _STOP.is_set():
            break
        try:
            what(it, config.MUSIC_DIR / it["path"])
            it["state"] = state
            it.pop("why", None)
        except Exception as e:
            print(f"[tags] {it['path']} : {e}", flush=True)
            it["state"] = "error" if state == "done" else it.get("state")
            it["why"] = str(e) if isinstance(e, Changed) else tr("fichier non modifiable ou illisible")
        _progress(n)
    if items:
        navidrome.start_scan()


class Changed(Exception):
    """Le fichier n'est plus comme on l'avait lu : on n'y touche pas."""


def _still(path, values):
    if not path.is_file():
        raise Changed(tr("fichier déplacé depuis l'analyse"))
    have = tags.read(path)
    if any((have.get(k) or []) != v for k, v in values.items()):
        raise Changed(tr("tags changés depuis l'analyse"))


def _repair(it, path):
    if it["new"] and path.is_file():
        have = tags.read(path)
        if all(have.get(k) == v for k, v in it["new"].items()):
            return                               # écrit juste avant une coupure : reste à le noter
    _still(path, it["old"])

    def write(tmp):
        tags.write_tags(tmp, **it["new"])
        it["covered"] = bool(it["cover"] and tags.add_cover(tmp, dict(it["names"])))
    library.rewrite(path, write)


def _undo(it, path):
    _still(path, it["new"])

    def write(tmp):
        tags.put_back(tmp, it["old"])
        if it.get("covered"):
            tags.drop_cover(tmp)
    library.rewrite(path, write)


def _run(state, work):
    try:
        work()
    except Exception:
        traceback.print_exc()
    REPAIR.data.update(state="ready", ts=time.time(), last=state, stopped=_STOP.is_set())
    _save()


def _start(state, work):
    with _START:
        if REPAIR.data.get("state") in WORKING:
            raise ValueError(tr("Une réparation des tags est déjà en cours."))
        if library.missing():
            raise ValueError(tr("la musique est introuvable : disque ou NAS débranché ?"))
        _STOP.clear()
        REPAIR.data.update(state=state, done=0, total=0)
        _save()
    threading.Thread(target=_run, args=(state, work), daemon=True).start()


def scan():
    _start("scan", _scan)


def apply(ids, all_but):
    """Écrit les changements de `ids`, ou avec `all_but` tous sauf eux."""
    items = [i for i in REPAIR.data.get("items") or [] if not i.get("state") and (i["id"] in ids) != all_but]
    if not items:
        raise ValueError(tr("Rien n'est coché."))
    _start("apply", lambda: _each(items, _repair, "done"))


def undo():
    items = [i for i in REPAIR.data.get("items") or [] if i.get("state") == "done"]
    if not items:
        raise ValueError(tr("Rien à annuler."))
    _start("undo", lambda: _each(items[::-1], _undo, None))      # les plus récentes d'abord


def stop():
    _STOP.set()


def resume():
    """Au démarrage : un travail coupé par un redémarrage est rendu tel quel, à relancer à la main."""
    if REPAIR.data.get("state") in WORKING:
        REPAIR.data.update(state="ready", last=REPAIR.data["state"], stopped=True)
        _save()


def view(offset=0):
    d = REPAIR.data
    items = d.get("items") or []
    # Ce qui change un nom d'abord, puis ce qui ne fait qu'ajouter
    todo = sorted((i for i in items if not i.get("state")), key=lambda i: not any(i["old"].values()))
    busy = d.get("state") in WORKING
    return {"state": d.get("state") or "", "last": d.get("last") or "", "stopped": bool(d.get("stopped")),
            "done": d.get("done", 0), "total": d.get("total", 0), "ts": d.get("ts"),
            "todo": len(todo), "repaired": sum(i.get("state") == "done" for i in items),
            "failed": [{"title": i["title"], "why": i.get("why")} for i in items if i.get("why")][:20],
            "items": [] if busy else [{k: i[k] for k in ("id", "path", "title", "artist", "old", "new", "cover")}
                                      for i in todo[offset:offset + PAGE]]}
