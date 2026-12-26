"""Ce que Lyrathek garde dans des fichiers JSON : le fil de messages et les dictionnaires partagés.

Chaque fichier est lu une fois, au démarrage : un seul programme les écrit. Modifier `data`
avec `lock`, puis appeler save().
"""
import json
import os
import secrets
import threading
import time
from datetime import datetime

from .. import config

FEED_KEEP = 60                       # messages gardés par compte


def is_gone(user):
    """Ce compte a été supprimé, et personne n'a repris son nom."""
    return not (GONE.data.get(user) or {"back": True})["back"]


def read(path):
    """Le dictionnaire d'un fichier ; {} s'il manque. Abîmé, il est gardé à côté (.abime) :
    la prochaine écriture l'effacerait."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except FileNotFoundError:
        return {}
    except ValueError:
        pass
    aside = path.with_name(path.name + ".abime")
    path.replace(aside)
    print(f"[web] {path.name} est illisible : gardé dans {aside.name}", flush=True)
    return {}


class Feed:
    """Le fil de messages de chaque compte."""
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.data = read(path)

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)
        except Exception as e:
            print(f"[web] fil non sauvé : {e}", flush=True)

    def add(self, user, text, buttons=None, kind="bot", extra=None, replace=None):
        """Ajoute un message et renvoie son id. `replace` : id d'un message périmé à retirer."""
        if is_gone(user):                        # la fin d'un travail déjà commencé
            return None
        mid = f"w{int(time.time() * 1000)}{secrets.token_hex(2)}"
        with self.lock:
            lst = self.data.setdefault(user, [])
            if replace:
                lst[:] = [it for it in lst if it["id"] != replace]
            lst.append({"id": mid, "ts": time.time(), "text": text,
                        "buttons": buttons or [], "kind": kind, "used": None,
                        "extra": extra})
            del lst[:-FEED_KEEP]
            self.save()
        return mid

    def mark_used(self, user, mid, label):
        with self.lock:
            for it in self.data.get(user, []):
                if it["id"] == mid:
                    it["used"] = label
            self.save()

    def update_extra(self, user, mid, fn):
        with self.lock:
            for it in self.data.get(user, []):
                if it["id"] == mid:
                    if not isinstance(it.get("extra"), dict):
                        it["extra"] = {}
                    fn(it["extra"])
            self.save()

    def get(self, user, mid):
        with self.lock:
            for it in self.data.get(user, []):
                if it["id"] == mid:
                    return dict(it)
        return None

    def items(self, user):
        with self.lock:
            return [dict(i) for i in self.data.get(user, [])]


# compte -> [message]. Un message : {id, ts, text ; kind: "me" (la personne), "bot" ou "artist" (une carte) ;
#   buttons: [{text, data}] ; used: réponse donnée, None tant qu'on peut répondre ;
#   extra: contenu d'une carte d'artiste, d'album ou de chaîne (artists.py), sinon None}
FEED = Feed(config.DATA_DIR / "feed.json")


class Store:
    """Petit dictionnaire JSON persistant (fichier en 600)."""
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.data = read(path)

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
            os.chmod(tmp, 0o600)
            tmp.replace(self.path)
        except Exception as e:
            print(f"[web] {self.path.name} non sauvé : {e}", flush=True)


# Jetons Subsonic, calculés à la connexion : le site agit AU NOM de la personne dans Navidrome.
# compte -> {t: md5(mot de passe + s), s: sel, ts: heure de la connexion}
TOKENS = Store(config.DATA_DIR / "tokens.json")

# Clés du raccourci iPhone. compte -> clé
KEYS = Store(config.DATA_DIR / "keys.json")

# Suivi des ajouts (arrivals.py). id d'ajout (history.py) -> {
#   sid: id du morceau dans Navidrome, dès qu'il y est ; found: heure où on l'y a vu ;
#   pl: déjà mis dans sa playlist ; told: arrivée annoncée ;
#   playlist: id de la playlist où il va au lieu de « Mes demandes » (True : aucune)}
TRACK = Store(config.DATA_DIR / "track.json")

# Playlists d'ailleurs suivies (playlists_follow.py). id -> {
#   user, name, url ; source: clé de playlist_sources.SOURCES ; sid: id chez la source ;
#   pid: id dans Navidrome ; tracks: [[artiste, titre]] dans l'ordre de la source ;
#   ids: {track_key: id du morceau} ; final: {track_key: [artiste, titre] une fois rangé} ;
#   urls: {track_key: vidéo à télécharger} ; tried: {track_key: heure de l'essai} ;
#   found, total: morceaux présents / attendus ; created, synced: heures ;
#   cover: pochette d'origine ou None ; cover_ts: heure où on l'a cherchée ;
#   off: raison de l'arrêt du suivi}
FOLLOW = Store(config.DATA_DIR / "followed.json")

# Playlists automatiques. compte -> {clé de playlist_auto.AUTO: id Navidrome, ou "off" si supprimée}
AUTOPL = Store(config.DATA_DIR / "autopl.json")

# Artistes suivis (artist_follow.py). id -> {
#   user, name, cover ; browseId: page YouTube Music, ou channel: adresse de la chaîne YouTube ;
#   cap: titres par semaine, 0 = sans limite ; known: [ids des sorties déjà vues] ;
#   queue: [morceaux à télécharger ; tries: nuits où il a échoué] ; week, week_n: semaine et titres déjà pris cette semaine ;
#   got: titres pris en tout ; created, checked, last: heures ; off: heure de l'arrêt}
ARTFOL = Store(config.DATA_DIR / "artists.json")

# Découvertes de la semaine (discoveries.py). compte -> {
#   pid: id de la playlist ; week: semaine en cours ; done: semaine dont la recherche est finie ;
#   shown: [ids] dans la playlist ;
#   seen: [clés jamais à reproposer] ; off: raison de l'arrêt ;
#   items: [{key, artist, title, week, because: artiste écouté qui y a mené, ts,
#            rid: id d'ajout, sid: id Navidrome, kept: écoutée donc gardée, gone: raison du retrait}]}
DISC = Store(config.DATA_DIR / "discover.json")

# Playlists de fêtes, communes (holidays.py). clé de la fête -> {
#   tag: année ; pid: id de la playlist ; owner: compte qui la porte ; shown: [ids] dedans ;
#   tried, final: comme dans FOLLOW ; dl_done: découvertes déjà cherchées ;
#   until: gardée jusqu'à cette heure (essai depuis l'Admin)}
FETES = Store(config.DATA_DIR / "fetes.json")

# Pochettes posées (covers.py). id de playlist -> {
#   tag: modèle utilisé, "source" (celle d'origine) ou "manual" (posée à la main : on n'y touche plus) ;
#   sig: empreinte du contenu ; md5: empreinte de l'image ; name ; ts}. Avant : le tag seul.
COVERS = Store(config.DATA_DIR / "covers.json")

# La file (work.py), pour la reprendre après un redémarrage.
# {short: [[compte, nom du travail, arguments]] demandes courtes ; lots: pareil, gros lots ;
#  later: [[heure, compte, nom du travail, arguments]]}
SAVED = Store(config.DATA_DIR / "queue.json")

# Les tâches de nuit (nightly.py). {done: jour des dernières, « 2026-12-26 »}
NIGHT = Store(config.DATA_DIR / "nightly.json")

# Réparer les tags (tag_repair.py). {state: "scan", "apply", "undo" pendant un travail, puis "ready" ; last: le dernier ;
#   stopped: arrêté avant la fin ; done, total ; ts ;
#   items: [{id, path, title, artist ; old, new: {tag: [valeurs]} ; cover: pochette à trouver ;
#            names: ce qui sert à la chercher ; state: "done", "error" ou absent ; covered: pochette ajoutée ; why}]}
REPAIR = Store(config.DATA_DIR / "retag.json")

# Choix de chaque compte. compte -> {lang: "fr" | "en", mode: "simple" | "full"}
PREFS = Store(config.DATA_DIR / "prefs.json")

# Comptes supprimés. compte -> {ts: un cookie donné avant ne vaut plus rien ;
#   back: un compte du même nom a été recréé depuis}
GONE = Store(config.DATA_DIR / "gone.json")


def lang_of(user):
    return (PREFS.data.get(user) or {}).get("lang")


def set_pref(user, **values):
    with PREFS.lock:
        PREFS.data.setdefault(user, {}).update(values)
        PREFS.save()


def this_week(now=None):
    """La semaine, comme elle est notée dans ARTFOL et DISC : « 2026-W52 »."""
    y, w, _ = (now or datetime.now(config.timezone())).isocalendar()
    return f"{y}-W{w:02d}"
