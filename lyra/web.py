"""Le site de Lyrathek : demandes, playlists, inscription et administration.

On tape un titre, on colle un lien (YouTube, TikTok, Spotify…) ou on fait
écouter un son, et le morceau arrive tagué dans la bibliothèque. Le travail se
fait dans core.py, une demande à la fois ; ce module tient la file, le fil de
messages de chaque compte et les tâches de fond.

Connexion : le compte Navidrome, vérifié auprès de Navidrome.
"""
import base64
import functools
import hashlib
import hmac
import html
import http.client
import io
import ipaddress
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from difflib import SequenceMatcher
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from mutagen import File as MutagenFile
from mutagen import MutagenError

from . import (__version__, backup, config, core, db, files, i18n, library, navidrome, pace, player,
               playlist_cover, stats, updates)
from .i18n import tr
from . import fetes as FT            # playlists de fêtes
from . import playlists as PL        # import, suivi et playlists automatiques

# --- Réglages (config.py) ------------------------------------------------------
STATE_DIR = config.DATA_DIR
PREVIEW_DIR = STATE_DIR / "previews"
PREVIEW_SECONDS = config.PREVIEW_SECONDS
UPLOAD_MAX = config.UPLOAD_MAX_MB * 1024 * 1024
SESSION_DAYS = config.SESSION_DAYS
WEB_USERS = config.USERS             # vide = tous les comptes Navidrome
WEB_ADMINS = config.ADMINS
ARTIST_MAX = config.ARTIST_MAX
PLAYLIST_NAME = config.PLAYLIST_NAME
PL_MAX = config.PLAYLIST_MAX
PL_SYNC_MAX = config.PLAYLIST_SYNC_MAX
DISC_N = config.DISCOVER_WEEKLY
DISC_KEEP = config.DISCOVER_KEEP_DAYS
FEED_KEEP = 60                       # messages gardés par compte
PREVIEW_TTL = 2 * 86400              # extraits gardés 2 jours
ARTIST_LIST = 300                    # morceaux listés au plus pour un artiste
TRACK_EVERY = 90                     # s entre deux vérifications Navidrome
STATS_EVERY = 600                    # s entre deux relevés des écoutes
TRACK_DAYS = 7                       # on suit un ajout pendant 7 jours
COOKIE = "lyra_session"
OWN_FILES = (".mp3", ".m4a", ".flac", ".ogg", ".opus")   # morceaux qu'on peut ajouter


def is_gone(user):
    return not (GONE.data.get(user) or {"back": True})["back"]


# --- Fil de messages par compte ------------------------------------------------
class Feed:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        try:
            self.data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            self.data = {}

    def _save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)
        except Exception as e:
            print(f"[web] fil non sauvé : {e}", flush=True)

    def add(self, user, text, buttons=None, kind="bot", extra=None):
        if is_gone(user):                        # la fin d'un travail déjà commencé
            return None
        mid = f"w{int(time.time() * 1000)}{secrets.token_hex(2)}"
        with self.lock:
            lst = self.data.setdefault(user, [])
            lst.append({"id": mid, "ts": time.time(), "text": text,
                        "buttons": buttons or [], "kind": kind, "used": None,
                        "extra": extra})
            del lst[:-FEED_KEEP]
            self._save()
        return mid

    def mark_used(self, user, mid, label):
        with self.lock:
            for it in self.data.get(user, []):
                if it["id"] == mid:
                    it["used"] = label
            self._save()

    def update_extra(self, user, mid, fn):
        with self.lock:
            for it in self.data.get(user, []):
                if it["id"] == mid:
                    if not isinstance(it.get("extra"), dict):
                        it["extra"] = {}
                    fn(it["extra"])
            self._save()

    def get(self, user, mid):
        with self.lock:
            for it in self.data.get(user, []):
                if it["id"] == mid:
                    return dict(it)
        return None

    def items(self, user):
        with self.lock:
            return [dict(i) for i in self.data.get(user, [])]

    def clear(self, user):
        with self.lock:
            self.data[user] = []
            self._save()


FEED = Feed(STATE_DIR / "feed.json")


class Store:
    """Petit dictionnaire JSON persistant (fichier en 600)."""
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        try:
            self.data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            self.data = {}

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
            os.chmod(tmp, 0o600)
            tmp.replace(self.path)
        except Exception as e:
            print(f"[web] {self.path.name} non sauvé : {e}", flush=True)


# Jetons Subsonic des comptes (md5(mot de passe + sel), calculé à la connexion)
# -> le site peut gérer la playlist « Mes demandes » AU NOM de la personne.
TOKENS = Store(STATE_DIR / "tokens.json")
# Clés du raccourci iPhone : clé -> compte
KEYS = Store(STATE_DIR / "keys.json")
# Suivi des ajouts : id d'ajout -> {sid, found, pl}
TRACK = Store(STATE_DIR / "track.json")
# Playlists externes suivies : id -> {user, source, url, name, pid, tracks, final, …}
FOLLOW = Store(STATE_DIR / "followed.json")
# Playlists automatiques : compte -> {clé: id Navidrome | "off"}
AUTOPL = Store(STATE_DIR / "autopl.json")
# Artistes suivis : id -> {user, name, browseId, cap, known: [sorties vues], queue, …}
ARTFOL = Store(STATE_DIR / "artists.json")
# Découvertes de la semaine : compte -> {pid, week, items: [...], seen: [clés], off}
DISC = Store(STATE_DIR / "discover.json")
# Playlists de fêtes (communes) : clé -> {tag, pid, owner, final, tried, dl, until}
FETES = Store(STATE_DIR / "fetes.json")
# Pochettes posées sur les playlists : id playlist -> ce qui a été posé
COVERS = Store(STATE_DIR / "covers.json")


# File en cours, pour la reprendre après un redémarrage
SAVED = Store(STATE_DIR / "queue.json")
# Choix de chaque compte : compte -> {lang, mode}
PREFS = Store(STATE_DIR / "prefs.json")
# Comptes supprimés : {compte: {ts, back}}. Un cookie donné avant ts ne vaut plus rien ;
# back : un compte du même nom a été recréé depuis
GONE = Store(STATE_DIR / "gone.json")


core.set_notifier(FEED.add)


def lang_of(user):
    return (PREFS.data.get(user) or {}).get("lang")


def set_pref(user, **values):
    with PREFS.lock:
        PREFS.data.setdefault(user, {}).update(values)
        PREFS.save()


# --- File de travail : un seul traitement à la fois (yt-dlp, Shazam…) --------
class Work:
    """Deux files : les demandes courtes, puis les gros lots. Une demande remise à
    plus tard (limite horaire) retourne d'elle-même dans la première."""
    def __init__(self):
        self.cond = threading.Condition()
        self.short, self.lots, self.later = [], [], []
        self.lot = None                          # gros lot en cours

    def put(self, job, lot=False):
        with self.cond:
            (self.lots if lot else self.short).append(job)
            self.cond.notify()
            self._save()

    def postpone(self, job, until):
        with self.cond:
            self.later.append((until, job))
            self.cond.notify()
            self._save()

    def finished(self, job):
        with self.cond:
            if job is self.lot:
                self.lot = None
                self._save()

    def _save(self):
        """Lots et demandes remises à plus tard : ils durent, donc ils survivent à
        un redémarrage. Les refaire est sans danger, ce qui est rangé est sauté."""
        jobs = ([self.lot] if self.lot else []) + self.lots
        rows = {"lots": [[u, f.__name__, a] for u, f, a in jobs if f.__name__ != "<lambda>"],
                "later": [[t, u, f.__name__, a] for t, (u, f, a) in self.later]}
        if rows != SAVED.data:
            SAVED.data = json.loads(json.dumps(rows))
            SAVED.save()

    def forget(self, user):
        """Retire tout ce qu'un compte attendait."""
        with self.cond:
            self.short = [j for j in self.short if j[0] != user]
            self.lots = [j for j in self.lots if j[0] != user]
            self.later = [x for x in self.later if x[1][0] != user]
            self._save()

    def restore(self, functions):
        known = {f.__name__: f for f in functions}
        for u, name, args in SAVED.data.get("lots") or []:
            if name in known:
                self.lots.append((u, known[name], args))
        for until, u, name, args in SAVED.data.get("later") or []:
            if name in known:
                self.later.append((until, (u, known[name], args)))

    def get(self, lots=True, until=None):
        """(travail, gros lot ?) ; None si rien n'est arrivé avant l'heure `until`."""
        with self.cond:
            while True:
                now = time.time()
                due = [x for x in self.later if x[0] <= now]
                self.later = [x for x in self.later if x[0] > now]
                self.short += [job for _, job in due]
                if self.short:
                    return self.short.pop(0), False
                if lots and self.lots:
                    self.lot = self.lots.pop(0)
                    return self.lot, True
                if until is not None and now >= until:
                    return None
                ends = [x[0] for x in self.later] + ([until] if until is not None else [])
                self.cond.wait(max(0.01, min(ends) - now) if ends else None)

    def waiting(self, user=None):
        with self.cond:
            jobs = self.short + self.lots + [job for _, job in self.later]
        return sum(1 for job in jobs if user is None or job[0] == user)


WORK = Work()
_STATE = {"current": None, "lot": False, "pause": None}   # travail en cours


def enqueue(user, fn, *args):
    """Demande courte. Renvoie le nombre de demandes qui passent avant elle."""
    ahead = len(WORK.short) + (1 if _STATE["current"] is not None and not _STATE["lot"] else 0)
    WORK.put((user, fn, args))
    return ahead


def enqueue_lot(user, fn, *args):
    """Gros lot : passe après les demandes courtes, et au rythme de pace.py."""
    WORK.put((user, fn, args), lot=True)


def run_job(job, lot):
    user, fn, args = job
    before = dict(_STATE)                        # le lot qu'une demande courte interrompt
    _STATE.update(current=user, lot=lot, pause=None)
    with i18n.speaking(lang_of(user)), pace.batch(lot):
        try:
            fn(user, *args)
        except pace.Later as e:
            FEED.add(user, str(e))
            WORK.postpone(job, e.until)
        except pace.Refused as e:
            if user:
                FEED.add(user, str(e))
        except subprocess.TimeoutExpired:
            FEED.add(user, tr("⏱️ Trop long, abandonné. Réessaie."))
        except Exception as e:
            traceback.print_exc()
            FEED.add(user, tr("❌ Échec : {why}", why=core.fail_reason(str(e))))
        finally:
            _STATE.update(before)
            WORK.finished(job)


def worker():
    while True:
        run_job(*WORK.get())


def lot_wait(until, pause):
    """Attente d'un gros lot : les demandes courtes passent pendant ce temps."""
    if pause:
        _STATE["pause"] = until
        FEED.add(_STATE["current"], tr("☕ Pause jusqu'à {time}, pour ne pas télécharger trop vite. "
                                       "La suite reprend toute seule.", time=pace.clock(until)))
    while (work := WORK.get(lots=False, until=until)) is not None:
        run_job(*work)
    _STATE["pause"] = None


pace.set_idle(lot_wait)


def busy_info(user):
    mine = _STATE["current"] == user
    waiting = WORK.waiting(user)
    pause = _STATE["pause"] if mine else None
    return {"running": mine and not pause, "waiting": waiting,
            "pause": pace.clock(pause) if pause else None,
            "busy": _STATE["current"] is not None or WORK.waiting() > 0}


# --- Traitements ---------------------------------------------------------------
def job_text(user, text, no_artist=False):
    ch = CHANNEL_RE.search(text)
    if ch and offer_channel(user, ch.group(1)):
        return
    info = PL.detect(text, resolve=core.resolve_url)
    if info:
        pace.allowed()
        enqueue_lot(user, job_playlist_import, info)
        return
    m = core.SPOTIFY_RE.search(text)
    if m:
        pace.allowed()
        (enqueue if m[1] == "track" else enqueue_lot)(user, core.handle_spotify, m[1], m[2])
        return
    if not no_artist and offer_artist(user, text):
        return
    try:
        seed_artist, seed_title, specs, _clip, trusted = core.seed_from_spec(
            text, lambda t: FEED.add(user, t))
        core.process_track(user, seed_artist, seed_title,
                         download_specs=specs, trusted=trusted)
    except core.ShortMusicUnknown:
        FEED.add(user, tr("⚠️ Je n'ai pas réussi à identifier la musique de ce clip. Si tu "
                          "connais son titre (souvent dans la légende), écris-le et je le "
                          "récupère."))


def job_listen(user, path):
    try:
        if not core.shazam_ok():
            FEED.add(user, tr("🎧 Reconnaissance audio pas installée sur le serveur."))
            return
        FEED.add(user, tr("🎧 J'écoute…"))
        hit = None
        try:
            hit = core.shazam_id.recognize_file(path)
        except Exception as e:
            print(f"[web] shazam : {e}", flush=True)
        if not hit:
            FEED.add(user, tr("🤷 Pas reconnu. Essaie un passage plus long ou moins bruité "
                              "(le refrain, sans parler par-dessus), ou tape le titre."))
            return
        if hit.get("sure") is False:
            FEED.add(user, core.unsure_msg(hit))
            return
        FEED.add(user, tr("🎯 Reconnu : {artist} — {title}{note}",
                          artist=hit['artist'], title=hit['title'], note=core._speed_note(hit)))
        enqueue(user, job_heard, hit)
    finally:
        Path(path).unlink(missing_ok=True)


def job_heard(user, hit):
    core.process_track(user, hit["artist"] or None, hit["title"], trusted=hit)


def job_add_file(user, path, name):
    """Range un morceau envoyé par la personne : ses propres tags d'abord, sinon
    un nom de fichier « Artiste - Titre », sinon l'écoute (Shazam)."""
    path = Path(path)
    try:
        try:
            audio = MutagenFile(str(path), easy=True)
        except MutagenError:
            audio = None
        if audio is None:
            FEED.add(user, tr("⚠️ « {name} » n'est pas un fichier de musique lisible.", name=name))
            return
        tags = audio.tags or {}
        meta = {k: str((tags.get(k) or [""])[0]).strip() for k in ("artist", "title", "album")}
        if not (meta["artist"] and meta["title"]):
            stem = re.sub(r"^\d{1,3}(?:\s*[.)\-_]\s*|\s+)(?=\D)", "", Path(name).stem)
            artist, title = core._split_artist_title(stem.replace("_", " "))
            meta["artist"], meta["title"] = meta["artist"] or artist or "", meta["title"] or title or ""
        if not meta["artist"] and core.shazam_ok():
            try:
                hit = core.shazam_id.recognize_file(str(path))
            except Exception as e:
                print(f"[web] shazam : {e}", flush=True)
                hit = None
            if hit and hit.get("sure") is not False:
                meta.update(artist=hit["artist"], title=hit["title"], album=hit.get("album") or "")
        if not (meta["artist"] and meta["title"]):
            FEED.add(user, tr("⚠️ Je ne sais pas de qui est « {name} ». Renomme le fichier "
                              "« Artiste - Titre » et renvoie-le.", name=name))
            return
        own = core.already_owned(meta["artist"], meta["title"])
        label = f"{meta['artist']} — {meta['title']}"
        if own:
            FEED.add(user, tr("📚 Déjà dans Lyrathek : {label}", label=label))
            return
        core.write_tags(path, meta["title"], meta["artist"], meta["album"] or meta["title"])
        if path.suffix == ".mp3" and not core.has_cover(path):
            data, _src = core.find_cover(path, meta)
            if data:
                core.embed_cover(path, data=data)
        new = core.store(user, path, meta)
        FEED.add(user, tr("✅ Ajouté : {label}", label=label) if new
                 else tr("📚 Déjà dans Lyrathek : {label}", label=label))
    finally:
        path.unlink(missing_ok=True)


def job_action(user, data, mid, label):
    FEED.mark_used(user, mid, label)
    if data.startswith("ok:"):
        core.validate_pending(user, data[3:])
    elif data.startswith("no:"):
        core.discard_pending(user, data[3:])
    elif data.startswith("pk:"):
        _, pid, idx = data.split(":", 2)
        core.pick_pending(user, pid, int(idx))
    elif data.startswith("all:"):
        enqueue_lot(user, job_take_all, data[4:])


# --- Plusieurs morceaux d'un coup ------------------------------------------------
def take_many(user, tracks, label):
    """Télécharge une liste de candidats, avec progression et bilan."""
    ok, owned, fails = 0, 0, []
    total = len(tracks)
    t0 = time.time()
    for i, (c, local) in enumerate(tracks, 1):
        pace.between()
        try:
            if core.already_owned(c.get("artist"), c.get("title")):
                owned += 1
            elif core.fetch_candidate(user, c, local):
                ok += 1
            else:
                owned += 1
        except pace.Refused:
            raise
        except Exception as e:
            fails.append((c, core.fail_reason(str(e))))
            print(f"[web] échec « {c.get('artist')} - {c.get('title')} » : {e}",
                  flush=True)
        if total > 3 and (i % 5 == 0) and i < total:
            FEED.add(user, f"… {i}/{total}  ·  ✅ {ok}  ·  📚 {owned}  ·  "
                           f"❌ {len(fails)}")
    mins, secs = divmod(int(time.time() - t0), 60)
    lines = [tr("✅ {label} : {ok} ajouté(s), {owned} déjà dans Lyrathek, {n} échec(s) (en "
                "{mins} min {secs} s).",
                label=label, ok=ok, owned=owned, n=len(fails), mins=mins, secs=f"{secs:02d}")]
    for c, why in fails[:10]:
        lines.append(f"• {c.get('title')} — {why}")
    if ok:
        lines.append(tr("Ils arrivent dans l'application d'ici quelques minutes."))
    FEED.add(user, "\n".join(lines))


def job_take_all(user, pid):
    """« Tout prendre » sur un choix : toutes les propositions."""
    info = core._load_pending().get(pid)
    if not info:
        FEED.add(user, tr("⚠️ Ce choix n'est plus en attente."))
        return
    cands = info.get("candidates") or []
    local = info.get("path") if not info.get("predl") else None
    FEED.add(user, tr("⬇️ Je prends les {n} versions…", n=len(cands)))
    take_many(user, [(c, local if k == 0 else None) for k, c in enumerate(cands)],
              tr("Toutes les versions"))
    core._drop_pending(pid)


# --- Mode artiste : « Angèle » -> tous ses morceaux --------------------------
def _thumb(lst):
    return (lst or [{}])[-1].get("url") if lst else None


def _compact(s):
    return core._n(s).replace(" ", "")


def find_artist(text):
    """Le texte est-il un nom d'artiste YouTube Music ? Exact, ou mal écrit
    mais proche (« linkin parc », « angel » -> Angèle) : on le dit sur la carte
    et on propose les autres artistes proches (« Pas lui ? »). Pas de faux
    positif sur les recherches de titre : « Balance ton quoi » ou « Ordinary
    Kid selfish girl » restent des recherches de titre (et la carte garde le
    bouton « Je cherchais un titre »)."""
    yt = core.ytm()
    t = text.strip()
    if (not yt or not t or len(t) > 60 or core.URL_RE.search(t)
            or re.search(r"\s[-–—]\s", t) or len(t.split()) > 6):
        return None
    try:
        res = yt.search(t, filter="artists", limit=6) or []
    except Exception as e:
        print(f"[web] recherche artiste : {e}", flush=True)
        return None
    arts = []
    for r in res:
        name = r.get("artist") or r.get("title") or ""
        if r.get("browseId") and name and r["browseId"] not in {a["browseId"] for a in arts}:
            arts.append({"name": name, "browseId": r["browseId"],
                         "cover": _thumb(r.get("thumbnails")),
                         "sim": SequenceMatcher(None, _compact(t), _compact(name)).ratio()})
    if not arts:
        return None
    want = core._n(t)
    exact = next((a for a in arts if core._n(a["name"]) == want), None)
    if exact:
        best, typo = exact, False
    else:
        # faute de frappe : YouTube Music corrige souvent tout seul ; on exige
        # quand même une vraie ressemblance (et 4 lettres au moins)
        best = max(arts, key=lambda a: a["sim"])
        n = len(_compact(t))                  # mot court : plus exigeant
        if n < 4 or best["sim"] < (0.85 if n < 7 else 0.75):    # (« numb » ≠ « Numb.er »)
            return None
        typo = True
    alts = [{"name": a["name"], "browseId": a["browseId"], "cover": a["cover"]}
            for a in arts if a is not best and a["sim"] >= 0.5][:3]
    return {"name": best["name"], "browseId": best["browseId"], "cover": best["cover"],
            "typo": typo, "alts": alts}


def artist_tracks(art):
    yt = core.ytm()
    a = yt.get_artist(art["browseId"])
    songs = a.get("songs") or {}
    raw = []
    if songs.get("browseId"):                       # liste complète
        try:
            raw = yt.get_playlist(songs["browseId"], limit=ARTIST_LIST).get("tracks") or []
        except Exception as e:
            print(f"[web] liste complète impossible ({e}) -> top titres", flush=True)
    if not raw:
        raw = songs.get("results") or []
    out, seen = [], set()
    for r in raw:
        vid, title = r.get("videoId"), (r.get("title") or "").strip()
        if not vid or not title:
            continue
        key = core._n(title)
        if key in seen:
            continue
        seen.add(key)
        alb = r.get("album")
        out.append({"videoId": vid, "title": title,
                    "artist": ", ".join(x["name"] for x in (r.get("artists") or [])
                                        if x.get("name")) or art["name"],
                    "album": (alb.get("name") if isinstance(alb, dict) else alb) or None,
                    "cover": _thumb(r.get("thumbnails")),
                    "duration": r.get("duration") or ""})
    return out[:ARTIST_LIST], _thumb(a.get("thumbnails")) or art.get("cover"), a


def owned_titles(artist):
    """Titres (normalisés) de cet artiste déjà dans Navidrome, en 1 appel."""
    try:
        res = core.nd_call("search3", query=artist, songCount=500,
                         artistCount=0, albumCount=0)
    except Exception as e:
        print(f"[web] Navidrome : {e}", flush=True)
        return set()
    want = core._n(artist)
    return {core._n(s.get("title")) for s in (res.get("searchResult3") or {}).get("song") or []
            if want in core._n(s.get("artist"))}


def offer_artist(user, text):
    art = find_artist(text)
    if not art:
        return False
    return show_artist(user, art, text)


def show_artist(user, art, text):
    FEED.add(user, tr("🎤 {name} : je cherche ses morceaux…", name=art['name']))
    try:
        tracks, cover, raw = artist_tracks(art)
    except Exception as e:
        print(f"[web] artiste {art['name']} : {e}", flush=True)
        return False                                  # -> recherche normale
    if not tracks:
        return False
    have = owned_titles(art["name"])
    for t in tracks:
        t["owned"] = core._n(t["title"]) in have
    n_own = sum(t["owned"] for t in tracks)
    FEED.add(user, tr("🎤 {name} : {n} morceau(x) ({n_own} déjà dans Lyrathek).",
                      name=art['name'], n=len(tracks), n_own=n_own),
             kind="artist",
             extra={"name": art["name"], "cover": cover, "query": text,
                    "browseId": art["browseId"], "alts": art.get("alts") or [],
                    "sub": tr("pour « {query} »", query=text.strip()) if art.get("typo") else None,
                    "tracks": tracks, "albums": artist_albums(raw)})
    return True


def artist_albums(a):
    """Albums et EP de l'artiste (liste complète si YouTube Music la donne)."""
    sec = a.get("albums") or {}
    raw = sec.get("results") or []
    if sec.get("browseId") and sec.get("params"):
        try:
            raw = core.ytm().get_artist_albums(sec["browseId"], sec["params"]) or raw
        except Exception as e:
            print(f"[web] albums complets impossibles ({e})", flush=True)
    out = []
    for r in raw:
        if not r.get("browseId") or not r.get("title"):
            continue
        out.append({"title": r["title"], "browseId": r["browseId"],
                    "year": str(r.get("year") or ""),
                    "type": r.get("type") or tr("Album"),
                    "cover": _thumb(r.get("thumbnails"))})
    return out[:60]


def job_album(user, mid, k):
    """Ouvre un album : nouvelle liste de titres à cocher (même interface)."""
    it = FEED.get(user, mid)
    ex = (it or {}).get("extra") or {}
    albums = ex.get("albums") or []
    if not (0 <= k < len(albums)):
        FEED.add(user, tr("⚠️ Album introuvable."))
        return
    al = albums[k]
    alb = core.ytm().get_album(al["browseId"])
    cover = _thumb(alb.get("thumbnails")) or al.get("cover")
    artist = ", ".join(x["name"] for x in (alb.get("artists") or [])
                       if x.get("name")) or ex.get("name") or ""
    tracks = []
    for r in alb.get("tracks") or []:
        if not r.get("videoId") or not r.get("title"):
            continue
        tracks.append({"videoId": r["videoId"], "title": r["title"],
                       "artist": ", ".join(x["name"] for x in (r.get("artists") or [])
                                           if x.get("name")) or artist,
                       "album": alb.get("title") or al["title"], "cover": cover,
                       "duration": r.get("duration") or ""})
    if not tracks:
        FEED.add(user, tr("⚠️ Aucun titre lisible dans « {title} ».", title=al['title']))
        return
    have = owned_titles(ex.get("name") or artist)
    for t in tracks:
        t["owned"] = core._n(t["title"]) in have
    FEED.add(user, tr("📀 {title} — {n} titre(s)", title=al['title'], n=len(tracks)),
             kind="artist",
             extra={"name": al["title"], "sub": f"{al.get('type') or 'Album'} · "
                    f"{ex.get('name') or artist}{' · ' + al['year'] if al.get('year') else ''}",
                    "cover": cover, "query": None, "tracks": tracks,
                    "albums": [], "album": True})


def job_artist(user, mid, picks):
    it = FEED.get(user, mid)
    ex = (it or {}).get("extra") or {}
    tracks = ex.get("tracks") or []
    chosen = [tracks[k] for k in picks if 0 <= k < len(tracks)
              and not tracks[k].get("owned")]
    if not chosen:
        FEED.add(user, tr("Rien à télécharger : tout est déjà dans Lyrathek 👌"))
        return
    if len(chosen) > ARTIST_MAX:
        FEED.add(user, tr("⚠️ {n} morceaux, je prends les {artist_max} premiers (plafond). "
                          "Redemande ensuite pour la suite.",
                          n=len(chosen), artist_max=ARTIST_MAX))
        chosen = chosen[:ARTIST_MAX]
    FEED.add(user, tr("⬇️ {name} : {n} morceau(x) en cours…", name=ex.get('name'), n=len(chosen)))
    take_many(user, [(c, None) for c in chosen], ex.get("name") or tr("Artiste"))


def job_correct(user, pid, text, mid):
    FEED.mark_used(user, mid, f"✏️ {text}")
    if not core.correct_pending(user, pid, text):
        FEED.add(user, tr("⚠️ Ce morceau n'est plus en attente."))


def job_undo(user, rid):
    FEED.add(user, core.do_undo(rid))


# --- Extraits audio des propositions (choix à faire) ------------------------
# On écoute LA version proposée (cover, slowed, extended… ne sonnent pas pareil),
# donc l'extrait vient de sa vidéo YouTube Music, pas d'un aperçu Deezer.
# Morceau déjà téléchargé (quarantaine) -> découpé directement dans le fichier.
_PREV_SEM = threading.BoundedSemaphore(2)        # 2 yt-dlp d'extraits max
_PREV_LOCKS = {}
_PREV_LOCKS_LOCK = threading.Lock()


def _prev_key(cand):
    vid = cand.get("videoId")
    if vid:
        return "yt_" + "".join(ch for ch in vid if ch.isalnum() or ch in "-_")
    raw = f"{cand.get('artist') or ''}|{cand.get('title') or ''}".lower()
    return "q_" + hashlib.sha1(raw.encode()).hexdigest()[:16]


def _duration(path):
    try:
        p = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                            "format=duration", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True, timeout=30)
        return float(p.stdout.strip())
    except Exception:
        return 0.0


def _cut(src, dst):
    """30 s vers le refrain (≈30 % du morceau), fondu d'entrée/sortie, mp3."""
    d = _duration(src)
    n = PREVIEW_SECONDS
    start = 0.0 if d <= n + 5 else min(d * 0.30, d - n)
    tmp = dst.with_suffix(".part.mp3")
    fade = (f"afade=t=in:d=0.8,afade=t=out:st={max(0, n - 2)}:d=2")
    p = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.1f}",
                        "-t", str(n), "-i", str(src), "-vn", "-ac", "2",
                        "-b:a", "128k", "-af", fade, str(tmp)],
                       capture_output=True, text=True, timeout=120)
    if p.returncode != 0 or not tmp.exists():
        raise RuntimeError(f"ffmpeg : {(p.stderr or '')[-200:]}")
    tmp.replace(dst)


def _fetch_audio(cand, outdir):
    """Télécharge l'audio (sans conversion) de la version proposée."""
    pace.allowed()
    urls = []
    if cand.get("videoId"):
        urls.append(f"https://music.youtube.com/watch?v={cand['videoId']}")
    else:
        lab = f"{cand.get('artist') or ''} {cand.get('title') or ''}".strip()
        urls += core.yt_search_urls(lab, 2) if lab else []
    last = None
    for url in urls:
        cmd = [core.YTDLP, "-f", "bestaudio[ext=m4a]/bestaudio/best",
               "--no-playlist", *core.ytdlp_common(),
               "-o", str(Path(outdir) / "src.%(ext)s"), url]
        p = core.run(cmd, timeout=180)
        files = [f for f in Path(outdir).glob("src.*") if not f.name.endswith(".part")]
        if p.returncode == 0 and files:
            return files[0]
        last = (p.stderr or p.stdout or tr("yt-dlp a échoué"))[-300:]
    raise RuntimeError(last or tr("aucune source pour l'extrait"))


def make_preview(cand, local=None):
    """Renvoie le chemin d'un mp3 de ~30 s pour ce candidat (cache)."""
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    key = ("local_" + hashlib.sha1(str(local).encode()).hexdigest()[:16]
           if local else _prev_key(cand))
    dst = PREVIEW_DIR / f"{key}.mp3"
    if dst.exists() and dst.stat().st_size > 0:
        return dst
    with _PREV_LOCKS_LOCK:
        lock = _PREV_LOCKS.setdefault(key, threading.Lock())
    with lock:                                   # même extrait demandé 2 fois
        if dst.exists() and dst.stat().st_size > 0:
            return dst
        if local and Path(local).exists():
            _cut(local, dst)
            return dst
        with _PREV_SEM:
            with tempfile.TemporaryDirectory(dir=core.TMPDIR) as tmp:
                _cut(_fetch_audio(cand, tmp), dst)
        return dst


def purge_previews():
    now = time.time()
    for f in PREVIEW_DIR.glob("*.mp3"):
        try:
            if now - f.stat().st_mtime > PREVIEW_TTL:
                f.unlink()
        except Exception:
            pass


def find_choice(user, mid, data):
    """(candidat complet, fichier local ou None) pour un bouton de choix encore
    actif du fil de `user`. None si expiré / pas à lui."""
    if data.startswith("ar:"):
        raw = FEED.get(user, mid)
        if not raw or raw.get("kind") != "artist" or raw.get("used"):
            return None
        tracks = (raw.get("extra") or {}).get("tracks") or []
        try:
            k = int(data[3:])
        except ValueError:
            return None
        return (tracks[k], None) if 0 <= k < len(tracks) else None
    it = next((x for x in feed_view(user) if x["id"] == mid), None)
    if not it or data not in {b["data"] for b in it["buttons"]}:
        return None
    parts = data.split(":")
    info = core._load_pending().get(parts[1]) or {}
    cands = info.get("candidates") or []
    if parts[0] == "pk" and len(parts) == 3:
        k = int(parts[2])
    elif parts[0] == "ok" and not info.get("predl"):
        k = 0
    else:
        return None
    if k >= len(cands):
        return None
    # Quarantaine : le fichier téléchargé est l'audio du candidat n°1
    local = info.get("path") if (k == 0 and not info.get("predl")) else None
    return cands[k], local


def warm_choices(user, mid):
    """Prépare en arrière-plan les extraits d'un message de choix."""
    purge_previews()
    it = next((x for x in feed_view(user) if x["id"] == mid), None)
    for b in (it or {}).get("buttons") or []:
        if not b.get("cand"):
            continue
        got = find_choice(user, mid, b["data"])
        if got:
            threading.Thread(target=_warm_one, args=got, daemon=True).start()


def _warm_one(cand, local):
    try:
        make_preview(cand, local)
    except Exception as e:
        print(f"[web] extrait impossible ({cand.get('artist')} — "
              f"{cand.get('title')}) : {str(e)[:120]}", flush=True)


# --- Sessions (cookie signé HMAC) et connexion Navidrome ---------------------
_SECRET = {"key": None}


def _sign(payload):
    if _SECRET["key"] is None:
        _SECRET["key"] = config.secret()
    return hmac.new(_SECRET["key"], payload.encode(), hashlib.sha256).hexdigest()[:32]


def make_cookie(user):
    exp = int(time.time()) + SESSION_DAYS * 86400
    raw = base64.urlsafe_b64encode(user.encode()).decode().rstrip("=")
    payload = f"{raw}.{exp}"
    return f"{payload}.{_sign(payload)}"


def read_cookie(header):
    if not header:
        return None
    for part in header.split(";"):
        k, _, v = part.strip().partition("=")
        if k != COOKIE:
            continue
        try:
            raw, exp, sig = v.split(".")
            if not hmac.compare_digest(sig, _sign(f"{raw}.{exp}")):
                return None
            if int(exp) < time.time():
                return None
            user = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode()
            if WEB_USERS and user not in WEB_USERS:
                return None
            if int(exp) - SESSION_DAYS * 86400 <= (GONE.data.get(user) or {"ts": 0})["ts"]:
                return None
            return user
        except Exception:
            return None
    return None


def navidrome_login(user, password):
    """Vérifie les identifiants auprès de Navidrome (API Subsonic, ping).
    Si OK, garde le jeton (pas le mot de passe) pour la playlist."""
    salt = secrets.token_hex(6)
    token = hashlib.md5((password + salt).encode()).hexdigest()
    q = {"u": user, "t": token, "s": salt, "v": "1.16.1", "c": "lyra-web",
         "f": "json"}
    url = f"{config.NAVIDROME_URL}/rest/ping?{urllib.parse.urlencode(q)}"
    with urllib.request.urlopen(url, timeout=15) as r:
        res = json.loads(r.read().decode("utf-8"))["subsonic-response"]
    ok = res.get("status") == "ok"
    if ok:
        if is_gone(user):                        # recréé depuis : un compte tout neuf
            with GONE.lock:
                GONE.data[user]["back"] = True
                GONE.save()
        with TOKENS.lock:
            TOKENS.data[user] = {"t": token, "s": salt, "ts": time.time()}
            TOKENS.save()
    return ok


# --- Inscription : code d'invitation -> compte Navidrome --------------------
USER_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,29}$")


def nd_admin_token():
    """Jeton de l'API native de Navidrome (compte admin)."""
    req = urllib.request.Request(
        f"{config.NAVIDROME_URL}/auth/login", method="POST",
        data=json.dumps({"username": config.NAVIDROME_USER,
                         "password": config.NAVIDROME_PASSWORD}).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        res = json.loads(r.read().decode("utf-8"))
    if not res.get("isAdmin"):
        raise RuntimeError(tr("le compte {navidrome_user} n'est pas administrateur dans "
                              "Navidrome",
                              navidrome_user=config.NAVIDROME_USER))
    return res["token"]


def nd_create_user(user, password, name):
    tok = nd_admin_token()
    req = urllib.request.Request(
        f"{config.NAVIDROME_URL}/api/user", method="POST",
        data=json.dumps({"userName": user, "name": name or user,
                         "password": password, "isAdmin": False}).encode(),
        headers={"Content-Type": "application/json",
                 "x-nd-authorization": f"Bearer {tok}"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        if e.code in (400, 409, 422) or "exist" in body.lower() or "unique" in body.lower():
            raise ValueError(tr("Ce nom d'utilisateur est déjà pris, choisis-en un autre."))
        raise RuntimeError(f"Navidrome HTTP {e.code} : {body[:200]}")


def nd_users():
    """{identifiant en minuscules: compte Navidrome}, sans le compte de service."""
    return {u["userName"].lower(): u for u in nd_native("GET", "/api/user?_start=0&_end=1000") or []
            if u["userName"] != config.NAVIDROME_USER or u["userName"].lower() in WEB_ADMINS}


def protected(user, account=None):
    """Les administrateurs ne se suppriment pas d'ici : Lyrathek resterait sans personne."""
    return (user in WEB_ADMINS or user == config.NAVIDROME_USER.lower()
            or bool((account or {}).get("isAdmin")))


def delete_account(admin, user):
    """Supprime un compte : dans Navidrome (avec ses playlists et ses favoris), puis
    tout ce que Lyrathek garde sur lui. Les morceaux restent : ils sont à tout le monde."""
    account = nd_users().get(user)
    if protected(user, account):
        raise ValueError(tr("Un compte administrateur ne peut pas être supprimé ici."))
    if account:
        nd_native("DELETE", f"/api/user/{urllib.parse.quote(account['id'])}")
    with GONE.lock:
        GONE.data[user] = {"ts": int(time.time()), "back": False}
        GONE.save()
    WORK.forget(user)
    for store in (TOKENS, PREFS, AUTOPL, DISC):
        with store.lock:
            store.data.pop(user, None)
            store.save()
    with KEYS.lock:
        KEYS.data = {k: v for k, v in KEYS.data.items() if user not in (k, v)}
        KEYS.save()
    for store in (FOLLOW, ARTFOL):
        with store.lock:
            store.data = {k: v for k, v in store.data.items() if v.get("user") != user}
            store.save()
    core.forget_user(user)
    stats.forget(user)
    with FEED.lock:
        FEED.data.pop(user, None)
        FEED._save()
    conn = db.connect()
    try:
        db.delete_user(conn, user)
    finally:
        conn.close()
    print(f"[web] compte supprimé par {admin} : {user}", flush=True)


_SIGNUP_LOCK = threading.Lock()


def signup(code, user, password, birthday=None):
    """Crée le compte. Renvoie None si OK, sinon un message pour la personne."""
    code = (code or "").strip().upper()
    user = (user or "").strip().lower()
    if not USER_RE.match(user):
        return (tr("Identifiant : 3 à 30 caractères, lettres minuscules, chiffres, point, "
                   "tiret (ex. « marie » ou « marie.d »)."))
    if len(password or "") < 8:
        return tr("Mot de passe : 8 caractères minimum.")
    if birthday and not re.match(r"^(\d{4}-)?\d{2}-\d{2}$", birthday):
        birthday = None
    with _SIGNUP_LOCK:                       # un code = un compte, même en rafale
        conn = db.connect()
        try:
            ok, why = db.validate_invite(conn, code)
            if not ok:
                return {"code inconnu": tr("Ce code d'invitation n'existe pas. Vérifie-le "
                                           "(format LYRA-XXXX-XXXX)."),
                        "code déjà utilisé": tr("Ce code a déjà servi. Demande-en un "
                                                   "nouveau à la personne qui gère Lyrathek."),
                        "code expiré": tr("Ce code a expiré. Demande-en un nouveau.")
                        }.get(why, why)
            try:
                nd_create_user(user, password, user)
            except ValueError as e:
                return str(e)
            db.consume_invite(conn, code, user)
            db.create_user(conn, user, birthday=birthday, invite_code=code)
        finally:
            conn.close()
    print(f"[web] inscription : {user} (code {code})", flush=True)
    return None


def _invite_link(code):
    """Lien d'inscription. Sans LYRA_PUBLIC_URL, la page le complète avec
    l'adresse qu'elle utilise elle-même."""
    return f"{config.PUBLIC_URL}/?code={code}"


def invites_view():
    """Codes d'invitation pour l'onglet Admin (actifs + 10 derniers utilisés)."""
    conn = db.connect()
    try:
        rows = db.list_invites(conn)
    finally:
        conn.close()
    now = db._now()
    active, done = [], []
    for r in rows:
        if r["used_by"]:
            st = "utilisé"
        elif r["expires_at"] and r["expires_at"] < now:
            st = "expiré"
        else:
            st = "actif"
        item = {"code": r["code"], "state": st, "note": r["note"] or "",
                "expires": (r["expires_at"] or "")[:10], "used_by": r["used_by"] or "",
                "link": _invite_link(r["code"])}
        (active if st == "actif" else done).append(item)
    return {"active": active, "done": done[:10]}


def invite_create(admin, note, days):
    note = (note or "").strip()[:60] or None
    try:
        days = int(days) if days else None
    except ValueError:
        days = None
    if days is not None and not 1 <= days <= 365:
        days = None
    with _SIGNUP_LOCK:
        conn = db.connect()
        try:
            code = db.create_invite(conn, expires_days=days, note=note)
        finally:
            conn.close()
    print(f"[web] code d'invitation créé par {admin} : {code}"
          f"{' (' + note + ')' if note else ''}", flush=True)
    return {"code": code, "link": _invite_link(code)}


def invite_revoke(admin, code):
    with _SIGNUP_LOCK:
        conn = db.connect()
        try:
            ok = db.revoke_invite(conn, (code or "").strip().upper())
        finally:
            conn.close()
    if ok:
        print(f"[web] code d'invitation retiré par {admin} : {code}", flush=True)
    return ok


def welcome(user):
    server = f" {config.LISTEN_URL}" if config.LISTEN_URL else ""
    FEED.add(user, tr("👋 Bienvenue sur Lyrathek, {user} !\n\n1️⃣ Installe l'application : "
                      "Amperfy sur iPhone "
                      "(https://apps.apple.com/app/amperfy-music/id1530145038), Symfonium "
                      "ou Substreamer sur Android.\n2️⃣ Ajoute le serveur{server} avec ton "
                      "identifiant « {user} » et ton mot de passe.\n3️⃣ Ici, demande les "
                      "musiques que tu veux : écris un titre, colle un lien ou fais écouter "
                      "un son 🎧\n\nTes demandes arrivent toutes seules dans ta playlist « "
                      "{playlist_name} ».",
                      user=user, server=server, playlist_name=PLAYLIST_NAME))


def user_url(user, endpoint, **params):
    """Adresse d'un appel Subsonic AU NOM du compte (jeton gardé à la connexion)."""
    tok = TOKENS.data.get(user)
    if not tok:
        raise PermissionError(tr("pas de jeton (reconnexion nécessaire)"))
    q = {"u": user, "t": tok["t"], "s": tok["s"], "v": "1.16.1",
         "c": "lyra-web", "f": "json"}
    # plusieurs songIdToAdd possibles -> liste de tuples
    items = list(q.items())
    for k, v in params.items():
        for x in (v if isinstance(v, (list, tuple)) else [v]):
            items.append((k, x))
    return f"{config.NAVIDROME_URL}/rest/{endpoint}?{urllib.parse.urlencode(items)}"


def user_call(user, endpoint, **params):
    with urllib.request.urlopen(user_url(user, endpoint, **params), timeout=20) as r:
        res = json.loads(r.read().decode("utf-8"))["subsonic-response"]
    if res.get("status") != "ok":
        err = res.get("error") or {}
        if err.get("code") in (40, 41):         # mot de passe changé
            with TOKENS.lock:
                TOKENS.data.pop(user, None)
                TOKENS.save()
        raise RuntimeError(f"Navidrome : {err}")
    return res


def playlist_id(user):
    """Id de la playlist « Mes demandes » du compte (créée au besoin)."""
    res = user_call(user, "getPlaylists")
    for pl in (res.get("playlists") or {}).get("playlist") or []:
        if pl.get("name") == PLAYLIST_NAME and pl.get("owner") in (None, user):
            return pl["id"]
    res = user_call(user, "createPlaylist", name=PLAYLIST_NAME)
    pid = (res.get("playlist") or {}).get("id")
    if not pid:                                  # anciennes versions
        return playlist_id(user)
    try:
        user_call(user, "updatePlaylist", playlistId=pid,
                  comment=tr("Les morceaux demandés à Lyrathek"))
    except Exception:
        pass
    return pid


# --- Suivi : « en cours de rangement » -> « disponible » + playlist ----------
def track_pass():
    """Un passage : cherche dans Navidrome les ajouts du site pas encore vus,
    les met dans « Mes demandes », prévient d'un seul message par compte."""
    now = time.time()
    newly = {}                                   # compte -> [« artiste — titre »]
    to_pl = {}                                   # compte -> [song ids]
    changed = False
    for e in core._load_added():
        user = e.get("user")
        if not user or e.get("undone"):
            continue
        if now - e.get("ts", now) > TRACK_DAYS * 86400:
            continue
        st = TRACK.data.get(e["id"]) or {}
        if not st.get("sid"):
            try:
                song = core.already_owned(e.get("artist"), e.get("title"), recent=False)
            except Exception:
                song = None
            if not song or not song.get("id"):
                continue
            # import de playlist : il va dans SA playlist (pas « Mes demandes ») et
            # sans message « disponible » — mais on le marque arrivé (✅ dans Mes ajouts)
            frompl = st.get("playlist")
            st = {"sid": song["id"], "found": now, "pl": bool(frompl), "told": bool(frompl)}
            if frompl:
                st["playlist"] = frompl
            TRACK.data[e["id"]] = st
            changed = True
        if st.get("told") is False:
            newly.setdefault(user, []).append(
                (e["id"], f"{e.get('artist')} — {e.get('title')}"))
        if not st.get("pl") and user in TOKENS.data:
            to_pl.setdefault(user, []).append((e["id"], st["sid"]))
    for user, lst in to_pl.items():
        try:
            pid = playlist_id(user)
            user_call(user, "updatePlaylist", playlistId=pid,
                      songIdToAdd=[sid for _, sid in lst])
            for aid, _ in lst:
                TRACK.data[aid]["pl"] = True
        except Exception as e:
            print(f"[web] playlist de {user} : {e}", flush=True)
    told = {}
    for user, lst in newly.items():
        q = busy_info(user)
        if q["running"] or q["waiting"]:         # encore des téléchargements :
            continue                             # on attend la fin pour 1 message
        for aid, _ in lst:
            TRACK.data[aid]["told"] = True
        told[user] = [name for _, name in lst]
        arts = {n.split(" — ", 1)[0] for n in told[user]}
        if len(told[user]) > 1 and len(arts) == 1:      # même artiste : plus court
            told[user] = [n.split(" — ", 1)[1] for n in told[user]] + [f"@{arts.pop()}"]
    if changed or to_pl or told:
        with TRACK.lock:
            TRACK.save()
    for user, names in told.items():
        with i18n.speaking(lang_of(user)):
            pl = (tr(" Ils sont dans ta playlist « {playlist_name} ».", playlist_name=PLAYLIST_NAME)
                  if user in TOKENS.data else "")
            by = ""
            if names and names[-1].startswith("@"):
                by = tr(" de {artist}", artist=names.pop()[1:])
            if len(names) == 1:
                FEED.add(user, tr("🎵 Disponible dans l'appli : {names}.{pl}", names=names[0], pl=pl))
            else:
                more = f" (+{len(names) - 5})" if len(names) > 5 else ""
                FEED.add(user, tr("🎵 {n} morceaux{by} sont disponibles dans l'appli : "
                                  "{names}{more}.{pl}",
                                  n=len(names), by=by, names=', '.join(names[:5]), more=more, pl=pl))


def tracker():
    n = 0
    while True:
        time.sleep(TRACK_EVERY)
        n += 1
        try:
            track_pass()
        except Exception:
            traceback.print_exc()
        if n % 10 == 0:                          # ~15 min
            try:
                pl_refresh_pending()
            except Exception:
                traceback.print_exc()


# --- Playlists : import + suivi, et playlists automatiques -------------------
def lib_songs(user):
    """Tous les morceaux de la bibliothèque, vus par le compte (écoutes à lui)."""
    out, off = [], 0
    while True:
        res = user_call(user, "search3", query="", songCount=500, songOffset=off,
                        artistCount=0, albumCount=0)
        page = (res.get("searchResult3") or {}).get("song") or []
        out.extend(page)
        if len(page) < 500:
            return out
        off += 500


def nd_playlists(user):
    res = user_call(user, "getPlaylists")
    return {p["id"]: p for p in (res.get("playlists") or {}).get("playlist") or []
            if p.get("owner") in (None, user)}


def pl_make(user, name, comment):
    existing = {p.get("name") for p in nd_playlists(user).values()}
    final, n = name, 2
    while final in existing:                   # ne jamais écraser une playlist à soi
        final, n = f"{name} ({n})", n + 1
    res = user_call(user, "createPlaylist", name=final)
    pid = (res.get("playlist") or {}).get("id")
    if not pid:
        pid = next((i for i, p in nd_playlists(user).items() if p.get("name") == final), None)
    if pid and comment:
        try:
            user_call(user, "updatePlaylist", playlistId=pid, comment=comment)
        except Exception:
            pass
    return pid, final


def pl_set(user, pid, ids):
    """Remplace le contenu de la playlist (dans l'ordre donné)."""
    user_call(user, "createPlaylist", playlistId=pid, songId=list(ids))


def _key(a, t):
    return f"{PL.norm(a)}|{PL.base_title(t)}"


def _norm_tracks(items):
    """[(artiste, titre[, url])] -> ([(artiste, titre)] sans doublon, {clé: url})."""
    tracks, urls = [], {}
    for it in items:
        a, t = (it[0] or "").strip(), (it[1] or "").strip()
        if not t:
            continue
        if (a, t) not in tracks:
            tracks.append((a, t))
        if len(it) > 2 and it[2]:
            urls.setdefault(_key(a, t), it[2])
    return tracks, urls


def _last_added(user, since):
    for e in reversed(core._load_added()):
        if e.get("ts", 0) < since:
            break
        if e.get("user") == user and not e.get("undone"):
            return e
    return None


def pl_rebuild(fid, songs=None):
    """Recompose la playlist suivie : les morceaux présents, dans l'ordre de la
    source. Renvoie le nombre de morceaux trouvés (None si la playlist a été
    supprimée dans l'appli : on arrête alors le suivi)."""
    f = FOLLOW.data.get(fid)
    if not f or f.get("off"):
        return 0
    user = f["user"]
    if f["pid"] not in nd_playlists(user):
        f["off"] = "supprimée dans l'appli"
        FEED.add(user, tr("📻 Tu as supprimé la playlist « {name} » : je ne la suis plus.",
                          name=f['name']))
        return None
    songs = songs if songs is not None else lib_songs(user)
    by_id = {s["id"]: s for s in songs}
    ids, seen = [], set()
    for a, t in f["tracks"]:
        k = _key(a, t)
        sid = f["ids"].get(k)
        if sid not in by_id:
            want = f["final"].get(k) or [a, t]
            hit = PL.best_match(want[0], want[1], songs) or PL.best_match(a, t, songs)
            sid = hit["id"] if hit else None
            if sid:
                f["ids"][k] = sid
        if sid and sid not in seen:
            seen.add(sid)
            ids.append(sid)
    pl_set(user, f["pid"], ids)
    f["found"], f["total"], f["rebuilt"] = len(ids), len(f["tracks"]), time.time()
    return len(ids)


def _download(user, tracks, f, budget, label):
    """Télécharge les titres absents (dans la file du site, au nom du compte)."""
    ok = quarantined = 0
    fails = []
    if not config.DOWNLOADS:
        return ok, quarantined, fails
    for i, (a, t) in enumerate(tracks[:budget], 1):
        pace.between()
        t0 = time.time()
        f.setdefault("tried", {})[_key(a, t)] = int(t0)
        try:
            url = (f.get("urls") or {}).get(_key(a, t))
            # vidéo de la playlist (YouTube / SoundCloud) : on télécharge CELLE-LÀ,
            # avec l'artiste/titre de la playlist (sauf si la recherche trouve mieux)
            st = core.process_track(user, a, t,
                                  download_specs=[url] if url else None, announce=False,
                                  trusted={"artist": a, "title": t, "direct": True}
                                  if url and a else None)
            e = _last_added(user, t0)
            if e:
                f["final"][_key(a, t)] = [e.get("artist"), e.get("title")]
                with TRACK.lock:
                    TRACK.data[e["id"]] = {"playlist": f.get("pid") or True}
                    TRACK.save()
            if st == "ok":
                ok += 1
            elif st == "quarantine":
                quarantined += 1
        except pace.Refused:
            f["tried"].pop(_key(a, t), None)
            raise
        except Exception as ex:
            fails.append(f"{a} – {t}" if a else t)
            print(f"[playlists] échec « {a} - {t} » : {ex}", flush=True)
        if i % 10 == 0 and i < min(len(tracks), budget):
            FEED.add(user, tr("… {label} : {i}/{n} téléchargés",
                              label=label, i=i, n=min(len(tracks), budget)))
    return ok, quarantined, fails


def job_playlist_import(user, info):
    src = PL.SOURCES.get(info["source"], info["source"])
    if user not in TOKENS.data:
        FEED.add(user, tr("⚠️ Pour créer la playlist dans l'appli, reconnecte-toi une fois "
                          "(bouton « Se déconnecter » puis connexion)."))
        return
    for fid, f in FOLLOW.data.items():
        if f["user"] == user and f["source"] == info["source"] and f["sid"] == info["id"] \
                and not f.get("off"):
            FEED.add(user, tr("📻 Je suis déjà cette playlist (« {name} ») : je la "
                              "resynchronise.",
                              name=f['name']))
            return job_playlist_sync(user, fid, manual=True)
    FEED.add(user, tr("📻 Lecture de la playlist {src}…", src=src))
    try:
        name, items = PL.fetch(info)
    except Exception as e:
        FEED.add(user, tr("❌ Playlist {src} illisible : {why}", src=src, why=str(e)[:200]))
        return
    tracks, urls = _norm_tracks(items)
    if not tracks:
        FEED.add(user, tr("❌ La playlist {src} est vide ou privée.", src=src))
        return
    pid, final = pl_make(user, name, tr("Copie de « {name} » ({src}), resynchronisée chaque "
                                        "nuit par Lyrathek.",
                                        name=name, src=src))
    fid = secrets.token_hex(5)
    f = {"user": user, "source": info["source"], "sid": info["id"], "url": info["url"],
         "name": final, "pid": pid, "tracks": tracks, "ids": {}, "final": {}, "urls": urls,
         "created": time.time(), "synced": time.time(), "found": 0, "total": len(tracks)}
    with FOLLOW.lock:
        FOLLOW.data[fid] = f
        FOLLOW.save()
    songs = lib_songs(user)
    have = pl_rebuild(fid, songs)
    missing = [(a, t) for a, t in tracks if _key(a, t) not in f["ids"]]
    msg = tr("📻 Playlist « {final} » créée dans l'appli : {n} titres, {have} déjà dans Lyrathek.",
             final=final, n=len(tracks), have=have)
    if len(missing) > PL_MAX:
        rest = len(missing) - PL_MAX
        msg += (tr(" Je télécharge les {pl_max} premiers manquants (plafond). Les {rest} "
                   "autres suivront, {pl_sync_max} par nuit.",
                   pl_max=PL_MAX, rest=rest, pl_sync_max=PL_SYNC_MAX))
    elif missing:
        msg += (tr(" Je télécharge les {n} manquants. Ils s'ajouteront à la playlist au fur "
                   "et à mesure.",
                   n=len(missing)))
    FEED.add(user, msg)
    with FOLLOW.lock:
        FOLLOW.save()
    if missing:
        ok, q, fails = _download(user, missing, f, PL_MAX, f"« {final} »")
        msg = (tr("✅ « {final} » : {ok} téléchargé(s)", final=final, ok=ok)
               + (tr(", {q} à choisir (plus haut)", q=q) if q else "")
               + (tr(", {n} introuvable(s)", n=len(fails)) if fails else "")
               + tr(". Ils apparaissent dans la playlist dès leur rangement (quelques "
                    "minutes)."))
        if fails:
            msg += "\n❌ " + " · ".join(fails[:8]) + (f" (+{len(fails) - 8})" if len(fails) > 8 else "")
        FEED.add(user, msg)
        with FOLLOW.lock:
            FOLLOW.save()


def job_playlist_sync(user, fid, manual=False):
    """Relit la source : nouveaux titres téléchargés, retirés -> sortent de la playlist."""
    f = FOLLOW.data.get(fid)
    if not f or f.get("off") or f["user"] != user:
        return
    info = {"source": f["source"], "id": f["sid"], "url": f["url"]}
    try:
        _name, items = PL.fetch(info)
    except Exception as e:
        print(f"[playlists] resynchro « {f['name']} » : {e}", flush=True)
        if manual:
            FEED.add(user, tr("❌ « {name} » : source illisible ({why}).",
                              name=f['name'], why=str(e)[:150]))
        return
    tracks, urls = _norm_tracks(items)
    if not tracks:
        return
    f.setdefault("urls", {}).update(urls)
    old = {_key(a, t) for a, t in f["tracks"]}
    added = [(a, t) for a, t in tracks if _key(a, t) not in old]
    removed = len(old - {_key(a, t) for a, t in tracks})
    f["tracks"], f["synced"] = tracks, time.time()
    songs = lib_songs(user)
    if pl_rebuild(fid, songs) is None:
        with FOLLOW.lock:
            FOLLOW.save()
        return
    tried = f.get("tried") or {}
    # à télécharger : les nouveaux, puis le reste jamais tenté (au-delà du plafond
    # de l'import) — par lots de PL_SYNC_MAX par nuit ; un échec n'est pas retenté
    missing = [(a, t) for a, t in added if _key(a, t) not in f["ids"]]
    missing += [(a, t) for a, t in tracks if _key(a, t) not in f["ids"]
                and _key(a, t) not in tried and (a, t) not in missing]
    if not config.DOWNLOADS:
        missing = []
    left = max(0, len(missing) - PL_SYNC_MAX)
    with FOLLOW.lock:
        FOLLOW.save()
    if added or removed or manual or missing:
        FEED.add(user, tr("📻 « {name} » resynchronisée : {n} nouveau(x), {removed} "
                          "retiré(s) à la source",
                          name=f['name'], n=len(added), removed=removed)
                       + (tr(", {n} à télécharger", n=min(len(missing), PL_SYNC_MAX))
                          + (tr(" (encore {left} les nuits suivantes)", left=left) if left else "") + "…"
                          if missing else "."))
    if missing:
        _download(user, missing, f, PL_SYNC_MAX, f"« {f['name']} »")
        with FOLLOW.lock:
            FOLLOW.save()


def pl_refresh_pending():
    """Toutes les ~15 min : ajoute aux playlists suivies les morceaux arrivés."""
    by_user = {}
    for fid, f in FOLLOW.data.items():
        if f.get("off") or f.get("found", 0) >= f.get("total", 0):
            continue
        if time.time() - max(f.get("synced", 0), f.get("created", 0)) > 3 * 86400:
            continue                     # rien de neuf attendu : on attend la nuit
        by_user.setdefault(f["user"], []).append(fid)
    for user, fids in by_user.items():
        if user not in TOKENS.data:
            continue
        i18n.set_lang(lang_of(user))
        try:
            songs = lib_songs(user)
            for fid in fids:
                before = FOLLOW.data[fid].get("found", 0)
                n = pl_rebuild(fid, songs)
                if n and n > before:
                    f = FOLLOW.data[fid]
                    FEED.add(user, tr("📻 {more} titre(s) de plus dans « {name} » "
                                      "({n}/{total}).",
                                      more=n - before, name=f['name'], n=n, total=f.get('total', n)))
        except Exception as e:
            print(f"[playlists] rafraîchissement {user} : {e}", flush=True)
    if by_user:
        with FOLLOW.lock:
            FOLLOW.save()
    for user, d in list(DISC.data.items()):
        if d.get("off") or d.get("week") != _week() or user not in TOKENS.data:
            continue
        try:
            before = len(d.get("shown") or [])
            n = disc_refresh(user)
            if n != before:
                with DISC.lock:
                    DISC.save()
        except Exception as e:
            print(f"[découvertes] rafraîchissement {user} : {e}", flush=True)


def auto_playlists(user):
    """Les 4 playlists automatiques du compte, recalculées."""
    songs = lib_songs(user)
    res = PL.compute_auto(songs, user)
    mine = AUTOPL.data.setdefault(user, {})
    existing = nd_playlists(user)
    made = []
    for key, name, comment in PL.AUTO:
        ids = res.get(key) or []
        pid = mine.get(key)
        if pid == "off":
            continue
        if pid and pid not in existing:          # supprimée dans l'appli : on respecte
            mine[key] = "off"
            continue
        if not pid:
            if len(ids) < PL.AUTO_MIN:
                continue                         # pas assez d'écoutes pour l'instant
            name = tr(name)
            pid, _ = pl_make(user, name, tr(comment) + tr(" Mise à jour chaque nuit par Lyrathek."))
            mine[key] = pid
            made.append(name)
        pl_set(user, pid, ids)
    with AUTOPL.lock:
        AUTOPL.save()
    if made:
        FEED.add(user, tr("✨ Nouvelles playlists automatiques dans l'appli : ")
                       + ", ".join(made) + tr(". Elles se mettent à jour chaque nuit "
                                              "d'après tes écoutes."))


# --- Découvertes de la semaine (musique extérieure) ---------------------------
def _week(now=None):
    y, w, _ = (now or datetime.now()).isocalendar()
    return f"{y}-W{w:02d}"


def _disc(user):
    return DISC.data.setdefault(user, {"pid": None, "week": None, "items": [], "seen": []})


def disc_playlist(user, d):
    """Id de la playlist « Découvertes » (créée au besoin). None si la personne
    l'a supprimée dans l'appli : on respecte, plus de découvertes."""
    if d.get("off"):
        return None
    if d.get("pid"):
        if d["pid"] in nd_playlists(user):
            return d["pid"]
        d["off"] = "supprimée dans l'appli"
        FEED.add(user, tr("🌍 Tu as supprimé « {discover_name} » : je n'en propose plus. "
                          "(Bouton « Réactiver » dans Mes ajouts → Mes playlists.)",
                          discover_name=tr(PL.DISCOVER_NAME)))
        return None
    d["pid"], _ = pl_make(user, tr(PL.DISCOVER_NAME),
                          tr("{disc_n} morceaux hors de Lyrathek, choisis d'après tes écoutes. "
                             "Renouvelée chaque lundi. Pas écoutés ni ❤️ en {more} semaines "
                             ": retirés de Lyrathek.",
                             disc_n=DISC_N, more=DISC_KEEP // 7))
    return d["pid"]


def disc_refresh(user):
    """Remet dans la playlist les découvertes de la semaine déjà arrivées."""
    d = DISC.data.get(user)
    if not d or d.get("off") or not d.get("pid"):
        return 0
    ids = []
    for it in d["items"]:
        if it.get("week") != d.get("week") or it.get("gone"):
            continue
        sid = it.get("sid") or (TRACK.data.get(it.get("rid") or "") or {}).get("sid")
        if sid:
            it["sid"] = sid
            ids.append(sid)
    if ids != d.get("shown"):
        pl_set(user, d["pid"], ids)
        d["shown"] = ids
    return len(ids)


def _disc_in_use(sid, owner):
    """Quelqu'un l'a écoutée, aimée, ou l'a dans une playlist suivie ?"""
    for fol in FOLLOW.data.values():
        if not fol.get("off") and sid in (fol.get("ids") or {}).values():
            return True
    for u in list(TOKENS.data):
        try:
            s = user_call(u, "getSong", id=sid).get("song") or {}
        except Exception:
            if u == owner:
                return True              # doute sur le compte concerné : on garde
            continue
        if int(s.get("playCount") or 0) > 0 or s.get("starred"):
            return True
    return False


def disc_cleanup(user):
    """Découvertes de plus de DISC_KEEP jours, jamais écoutées ni ❤️ (par
    personne) -> corbeille (_corbeille_music, récupérables)."""
    d = DISC.data.get(user)
    if not d:
        return
    now, gone = time.time(), []
    for it in d["items"]:
        if it.get("gone") or it.get("kept") or now - it.get("ts", now) < DISC_KEEP * 86400:
            continue
        sid = it.get("sid") or (TRACK.data.get(it.get("rid") or "") or {}).get("sid")
        if not sid:
            it["gone"] = "jamais arrivée"
            continue
        if _disc_in_use(sid, user):
            it["kept"] = True            # écoutée : elle reste, pour de bon
            continue
        msg = core.do_undo(it["rid"])
        it["gone"] = "corbeille" if msg.startswith("🗑") else (msg[:80] or "déjà retirée")
        if msg.startswith("🗑"):
            gone.append(f"{it['artist']} — {it['title']}")
    # on oublie les vieilles fiches (les clés restent dans « seen » : jamais reproposées)
    d["items"] = [it for it in d["items"] if now - it.get("ts", now) < (DISC_KEEP + 60) * 86400]
    with DISC.lock:
        DISC.save()
    if gone:
        FEED.add(user, tr("🧹 {n} découverte(s) jamais écoutée(s) retirée(s) de Lyrathek (dans "
                          "la corbeille, récupérables) : ",
                          n=len(gone)) + ", ".join(gone[:5])
                       + (f" (+{len(gone) - 5})" if len(gone) > 5 else "") + ".")


def job_discover(user, manual=False):
    if user not in TOKENS.data:
        if manual:
            FEED.add(user, tr("⚠️ Reconnecte-toi une fois (« Se déconnecter » puis "
                              "connexion) pour recevoir des découvertes."))
        return
    d = _disc(user)
    if manual and d.get("off"):
        d.pop("off", None)
        d["pid"] = None
    week = _week()
    if d.get("week") == week and not manual:
        return
    try:
        disc_cleanup(user)
    except Exception as e:
        print(f"[découvertes] ménage {user} : {e}", flush=True)
    songs = lib_songs(user)
    done = {it["key"] for it in d["items"] if it.get("week") == week}
    if manual and len(done) >= DISC_N:
        FEED.add(user, tr("🌍 Tes découvertes de cette semaine sont déjà là. Les suivantes : "
                          "lundi."))
        return
    cands = PL.discover_candidates(songs, f"{user}|{week}",
                                   exclude=set(d["seen"]) | done)
    if not cands:
        if manual:
            FEED.add(user, tr("🌍 Pas encore assez d'écoutes pour te proposer des "
                              "découvertes : écoute quelques morceaux dans l'appli et "
                              "réessaie."))
        return
    pid = disc_playlist(user, d)
    if not pid:
        with DISC.lock:
            DISC.save()
        return
    if d.get("week") != week:                    # nouvelle semaine : on repart de zéro
        d["week"], d["shown"] = week, None
        pl_set(user, pid, [])
    with DISC.lock:
        DISC.save()
    want, ok, tries, because = DISC_N - len(done), 0, 0, []
    FEED.add(user, tr("🌍 Je cherche tes {want} découvertes de la semaine…", want=want))
    for c in cands:
        if ok >= want or tries >= want * 2:
            break
        tries += 1
        pace.between()
        t0 = time.time()
        d["seen"].append(c["key"])
        try:
            st = core.process_track(user, c["artist"], c["title"], announce=False,
                                  trusted={"artist": c["artist"], "title": c["title"],
                                           "album": c.get("album"), "cover": c.get("cover")})
        except pace.Refused:
            raise
        except Exception as ex:
            print(f"[découvertes] échec « {c['artist']} - {c['title']} » : {ex}", flush=True)
            continue
        e = _last_added(user, t0)
        if st == "ok" and e:
            with TRACK.lock:
                TRACK.data[e["id"]] = {"playlist": pid}
                TRACK.save()
            d["items"].append({"key": c["key"], "artist": e.get("artist") or c["artist"],
                               "title": e.get("title") or c["title"], "rid": e["id"],
                               "ts": time.time(), "week": week, "because": c["because"]})
            ok += 1
            if c["because"] not in because:
                because.append(c["because"])
    d["seen"] = d["seen"][-1500:]
    with DISC.lock:
        DISC.save()
    if ok:
        FEED.add(user, tr("🌍 {ok} découverte(s) cette semaine, d'artistes proches de "
                          "{names} : playlist « {discover_name} » (elles arrivent au fur et "
                          "à mesure). Écoute ou ❤️ celles que tu veux garder : les autres "
                          "partiront dans {more} semaines.",
                          ok=ok, names=', '.join(because[:4]), discover_name=tr(PL.DISCOVER_NAME), more=DISC_KEEP // 7))
    elif manual:
        FEED.add(user, tr("🌍 Rien trouvé de neuf cette fois, je réessaie lundi."))


def disc_view(user):
    d = DISC.data.get(user) or {}
    week = _week()
    cur = [it for it in d.get("items") or [] if it.get("week") == week and not it.get("gone")]
    return {"off": bool(d.get("off")), "done": d.get("week") == week and bool(cur),
            "count": len(cur), "arrived": sum(1 for it in cur if it.get("sid")),
            "n": DISC_N, "keep_weeks": DISC_KEEP // 7}


# --- Artistes suivis : leurs nouveaux albums / singles arrivent seuls --------
ART_CAPS = (10, 25, 50, 0)          # titres par semaine (0 = sans limite)


def _fkey(x):
    """Ce qu'on suit : la page artiste YouTube Music, ou la chaîne YouTube."""
    return x.get("channel") or x.get("browseId")


def artist_followed(user, key):
    for fid, f in ARTFOL.data.items():
        if f["user"] == user and _fkey(f) == key and not f.get("off"):
            return fid
    return None


def artist_releases(browse_id):
    """Albums, EP et singles de l'artiste : [{id, title, type, year}]."""
    yt = core.ytm()
    a = yt.get_artist(browse_id)
    out, seen = [], set()
    for key, kind in (("albums", tr("Album")), ("singles", "Single")):
        sec = a.get(key) or {}
        raw = sec.get("results") or []
        if sec.get("browseId") and sec.get("params"):
            try:
                raw = yt.get_artist_albums(sec["browseId"], sec["params"]) or raw
            except Exception as e:
                print(f"[artistes] liste {key} complète impossible ({e})", flush=True)
        for r in raw:
            bid = r.get("browseId")
            if bid and r.get("title") and bid not in seen:
                seen.add(bid)
                out.append({"id": bid, "title": r["title"], "year": str(r.get("year") or ""),
                            "type": r.get("type") or kind})
    return out


def _week_n(f):
    """Titres déjà téléchargés cette semaine (remis à 0 chaque lundi)."""
    if f.get("week") != _week():
        f["week"], f["week_n"] = _week(), 0
    return f.get("week_n", 0)


def artist_follow(user, name, browse_id, cover, cap, channel=None):
    fid = artist_followed(user, channel or browse_id)
    if fid:
        ARTFOL.data[fid]["cap"] = cap
        with ARTFOL.lock:
            ARTFOL.save()
        return fid, False
    if channel:                                   # les vidéos actuelles = déjà vues
        known = [v["videoId"] for v in channel_videos(channel)[2]]
    else:                                         # le catalogue actuel = déjà vu
        known = [r["id"] for r in artist_releases(browse_id)]
    fid = secrets.token_hex(5)
    with ARTFOL.lock:
        ARTFOL.data[fid] = {"user": user, "name": name, "browseId": browse_id,
                            "channel": channel,
                            "cover": cover, "cap": cap, "known": known,
                            "queue": [], "created": time.time(), "checked": time.time(),
                            "got": 0, "last": None}
        ARTFOL.save()
    return fid, True


def job_artist_check(user, fid, manual=False):
    """Nouvelles sorties depuis la dernière fois -> file de l'artiste ->
    téléchargées dans la limite du plafond de la semaine."""
    f = ARTFOL.data.get(fid)
    if not f or f.get("off") or f["user"] != user:
        return
    try:
        if f.get("channel"):
            _n, _c, vids = channel_videos(f["channel"])
            rel = []
        else:
            vids, rel = [], artist_releases(f["browseId"])
    except Exception as e:
        print(f"[artistes] {f['name']} : {e}", flush=True)
        if manual:
            FEED.add(user, tr("❌ {name} : YouTube ne répond pas, je réessaie cette nuit.",
                              name=f['name']))
        return
    known = set(f["known"])
    new = [r for r in rel if r["id"] not in known]
    fresh = [v for v in vids if v["videoId"] not in known]
    have = owned_titles(f["name"]) if (new or fresh) else set()
    queued = {core._n(t["title"]) for t in f["queue"]}
    news = []
    vnew = []
    for v in reversed(fresh):                     # chaîne : les plus anciennes d'abord
        f["known"].append(v["videoId"])
        k = core._n(v["title"])
        if k in have or k in queued or core._n(f"{v['artist']} {v['title']}") in have:
            continue
        queued.add(k)
        f["queue"].append(v)
        vnew.append(v["title"])
    if vnew:
        news.append(tr("{n} nouvelle(s) vidéo(s) : ", n=len(vnew)) + ", ".join(f"« {t} »" for t in vnew[:4])
                    + (f" (+{len(vnew) - 4})" if len(vnew) > 4 else ""))
    for r in new:
        try:
            alb = core.ytm().get_album(r["id"])
        except Exception as e:
            print(f"[artistes] {r['title']} illisible : {e}", flush=True)
            continue                              # retentée la nuit prochaine
        f["known"].append(r["id"])
        cover = _thumb(alb.get("thumbnails"))
        artist = ", ".join(x["name"] for x in (alb.get("artists") or [])
                           if x.get("name")) or f["name"]
        n = 0
        for t in alb.get("tracks") or []:
            k = core._n(t.get("title"))
            if not t.get("videoId") or not k or k in have or k in queued:
                continue                          # déjà là (ex. single puis album)
            queued.add(k)
            f["queue"].append({"videoId": t["videoId"], "title": t["title"],
                               "artist": ", ".join(x["name"] for x in (t.get("artists") or [])
                                                   if x.get("name")) or artist,
                               "album": alb.get("title") or r["title"], "cover": cover})
            n += 1
        year = f", {r['year']}" if r.get("year") else ""
        what = tr(", {n} titre(s)", n=n) if n else ", rien de nouveau"
        news.append(f"« {r['title']} » ({r['type'].lower()}{year}{what})")
    f["checked"] = time.time()
    left = (f["cap"] - _week_n(f)) if f["cap"] else len(f["queue"])
    batch = f["queue"][:max(0, left)]
    with ARTFOL.lock:
        ARTFOL.save()
    if news:
        FEED.add(user, f"🆕 {f['name']} : " + " · ".join(news[:5])
                       + (f" (+{len(news) - 5})" if len(news) > 5 else "") + ".")
    elif manual:
        FEED.add(user, tr("🔔 {name} : rien de neuf pour l'instant", name=f['name'])
                       + (tr(" ({more} titre(s) en attente du plafond).",
                             more=len(f['queue']))
                          if f["queue"] else "."))
    if not batch:
        if f["queue"] and news:
            FEED.add(user, tr("⏳ {name} : plafond de la semaine atteint, {n} titre(s) "
                              "arriveront lundi.",
                              name=f['name'], n=len(f['queue'])))
        return
    ok, fails = 0, []

    def treated(new):                             # au fur et à mesure : un lot dure
        with ARTFOL.lock:
            if c not in f["queue"]:
                return
            f["queue"].remove(c)
            f["week_n"] = _week_n(f) + new
            f["got"] = f.get("got", 0) + new
            if new:
                f["last"] = time.time()
            ARTFOL.save()

    for c in batch:
        pace.between()
        t0 = time.time()
        try:
            new = (not core.already_owned(c.get("artist"), c.get("title"))
                   and core.fetch_candidate(user, c))
            treated(1 if new else 0)
            if not new:
                continue
            ok += 1
            e = _last_added(user, t0)
            if e:                                 # hors « Mes demandes »
                with TRACK.lock:
                    TRACK.data[e["id"]] = {"playlist": True}
                    TRACK.save()
        except pace.Refused:
            raise
        except Exception as ex:
            treated(0)
            fails.append(c["title"])
            print(f"[artistes] échec « {c['artist']} - {c['title']} » : {ex}", flush=True)
    FEED.add(user, tr("✅ {name} : {ok} nouveau(x) titre(s) ajouté(s)", name=f['name'], ok=ok)
                   + (tr(", {n} introuvable(s)", n=len(fails)) if fails else "")
                   + (tr(" ; {n} autre(s) lundi (plafond {cap}/semaine)",
                         n=len(f['queue']), cap=f['cap'])
                      if f["queue"] else "")
                   + tr(". Ils arrivent dans l'appli d'ici quelques minutes."))


def artists_view(user):
    out = []
    for fid, f in ARTFOL.data.items():
        if f["user"] != user or f.get("off"):
            continue
        out.append({"id": fid, "name": f["name"], "cover": f.get("cover"), "cap": f["cap"],
                    "got": f.get("got", 0), "waiting": len(f.get("queue") or []),
                    "checked": core._ago(f.get("checked")),
                    "last": core._ago(f["last"]) if f.get("last") else None})
    out.sort(key=lambda x: x["name"].lower())
    return out


# --- Chaînes YouTube (petits artistes absents de YouTube Music) --------------
CHANNEL_RE = re.compile(r"(https?://(?:www\.|m\.)?youtube\.com/(?:@[\w.\-%]+|channel/UC[\w-]+|"
                        r"c/[\w.\-%]+|user/[\w.\-%]+))(?:/(?:videos|featured|shorts|streams))?/?"
                        r"(?:[?#]\S*)?(?:\s|$)")


def channel_videos(base):
    """(nom de la chaîne, avatar, [vidéos {videoId, url, title, artist, …}])
    — de la plus récente à la plus ancienne. Artiste/titre nettoyés comme
    pour un lien direct (« NOMAD   Titan » de « Nomad Off » -> NOMAD / Titan)."""
    out = subprocess.run([core.YTDLP, "--flat-playlist", "-J",
                          "--no-warnings", "--playlist-end", str(ARTIST_LIST),
                          base.rstrip("/") + "/videos"],
                         capture_output=True, text=True, timeout=180)
    if out.returncode != 0:
        raise RuntimeError(tr("chaîne illisible"))
    data = json.loads(out.stdout)
    chan = (data.get("channel") or data.get("uploader") or data.get("title") or "")
    chan = re.sub(r"\s+-\s+(Videos|Vidéos)$", "", chan).strip() or tr("Chaîne YouTube")
    thumbs = data.get("thumbnails") or []
    avatar = next((t.get("url") for t in thumbs if "avatar" in (t.get("id") or "")), None) \
        or (thumbs[-1].get("url") if thumbs else None)
    vids = []
    for e in data.get("entries") or []:
        vid, title = e.get("id"), (e.get("title") or "").strip()
        if not vid or not title or title in ("[Private video]", "[Deleted video]"):
            continue
        if e.get("duration") and e["duration"] < 60:
            continue                              # extraits / shorts
        a, t = PL._tidy(e.get("uploader") or e.get("channel") or chan, title)
        d = int(e.get("duration") or 0)
        vids.append({"videoId": vid, "url": f"https://www.youtube.com/watch?v={vid}",
                     "title": t, "artist": a or chan, "album": None,
                     "cover": f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg",
                     "duration": f"{d // 60}:{d % 60:02d}" if d else ""})
    return chan, avatar, vids


def offer_channel(user, base):
    FEED.add(user, tr("📺 Je lis la chaîne YouTube…"))
    try:
        name, avatar, vids = channel_videos(base)
    except Exception as e:
        print(f"[web] chaîne {base} : {e}", flush=True)
        return False
    if not vids:
        return False
    artists = {}
    for v in vids:
        artists[v["artist"]] = artists.get(v["artist"], 0) + 1
    main = max(artists, key=artists.get)
    have = owned_titles(main)
    for v in vids:
        v["owned"] = core._n(v["title"]) in have
    FEED.add(user, tr("📺 {name} : {n} vidéo(s) ({n_own} déjà dans Lyrathek).",
                      name=name, n=len(vids), n_own=sum(v['owned'] for v in vids)), kind="artist",
             extra={"name": name, "cover": avatar, "query": None, "channel": base,
                    "sub": tr("Chaîne YouTube"), "tracks": vids, "albums": []})
    return True


# --- Propositions pendant la frappe (comme Spotify) ----------------------------
def _subs(txt):
    """« 8.7M subscribers » / « 8,7 M abonnés » -> 8700000 (0 si inconnu)."""
    m = re.search(r"([\d.,]+)\s*([KkMmBb]|k|M|Md|Mrd)?", str(txt or ""))
    if not m:
        return 0
    try:
        n = float(m.group(1).replace(",", "."))
    except ValueError:
        return 0
    mult = {"k": 1e3, "m": 1e6, "b": 1e9, "md": 1e9, "mrd": 1e9}.get((m.group(2) or "").lower(), 1)
    return int(n * mult)


_SUGG = {}
_SUGG_LOCK = threading.Lock()


def suggest(user, q):
    q = re.sub(r"\s+", " ", q or "").strip()[:80]
    if len(q) < 2 or core.URL_RE.search(q) or core.ytm() is None:
        return {"q": q, "words": [], "items": []}
    key = q.lower()
    with _SUGG_LOCK:
        hit = _SUGG.get(key)
    if not hit or time.time() - hit[0] > 600:
        yt = core.ytm()
        words, items = [], []
        try:
            words = [w for w in (yt.get_search_suggestions(q) or [])
                     if isinstance(w, str) and w.lower() != key][:4]
        except Exception as e:
            print(f"[suggest] mots : {e}", flush=True)
        try:
            res = yt.search(q, limit=10) or []
        except Exception as e:
            print(f"[suggest] recherche : {e}", flush=True)
            res = []
        arts, songs, seen, song_ids = [], [], set(), {}
        for r in res:
            typ = r.get("resultType")
            if typ == "artist" and r.get("browseId"):
                name = r.get("artist") or r.get("title") or ""
                if name and r["browseId"] not in seen:
                    seen.add(r["browseId"])
                    arts.append({"type": "artist", "name": name, "browseId": r["browseId"],
                                 "cover": _thumb(r.get("thumbnails")),
                                 "_subs": _subs(r.get("subscribers"))})
            elif typ in ("song", "video") and r.get("videoId") and r.get("title"):
                if r["videoId"] in seen:
                    continue
                seen.add(r["videoId"])
                alb = r.get("album")
                for x in r.get("artists") or []:
                    if x.get("id"):
                        song_ids[x["id"]] = song_ids.get(x["id"], 0) + 1
                songs.append({"type": "song", "videoId": r["videoId"], "title": r["title"],
                              "artist": ", ".join(x["name"] for x in (r.get("artists") or [])
                                                  if x.get("name")) or r.get("artist") or "",
                              "album": (alb.get("name") if isinstance(alb, dict) else alb) or None,
                              "cover": _thumb(r.get("thumbnails")),
                              "video": typ == "video", "duration": r.get("duration") or ""})
        if len(_compact(q)) >= 3:
            try:                                  # l'artiste tapé, même s'il n'est pas en tête
                                                  # (et pas un compte de fans qui lui ressemble)
                for r in yt.search(q, filter="artists", limit=3) or []:
                    name = r.get("artist") or r.get("title") or ""
                    if r.get("browseId") and name and r["browseId"] not in seen:
                        seen.add(r["browseId"])
                        arts.append({"type": "artist", "name": name, "browseId": r["browseId"],
                                     "cover": _thumb(r.get("thumbnails")),
                                     "_subs": _subs(r.get("subscribers"))})
            except Exception as e:
                print(f"[suggest] artistes : {e}", flush=True)
        cq = _compact(q)
        for a in arts:
            a["_sim"] = SequenceMatcher(None, cq, _compact(a["name"])).ratio()
        # « Twenty Øne Clique » (0,6) ne passe pas pour « twenty one pilots »
        arts = [a for a in arts if a["_sim"] >= 0.7 or cq in _compact(a["name"])]
        # même nom (« TWENTY ONE PILOT'S » / « Twenty One Pilots ») : le vrai est
        # celui qui signe les titres trouvés, ou le plus suivi ; un seul par nom
        arts.sort(key=lambda a: (-round(a["_sim"], 2), -song_ids.get(a["browseId"], 0),
                                 -a.get("_subs", 0)))
        once, kept = set(), []
        for a in arts:
            k = _compact(a["name"]).replace("s", "")
            if k not in once:
                once.add(k)
                kept.append(a)
        arts = kept
        # titre sans artiste (résultat « en tête » de YouTube Music) : c'est
        # celui qu'on a tapé, s'il est dans la recherche
        typed = next((a["name"] for a in arts if _compact(a["name"]) in cq
                      or cq in _compact(a["name"]) or a.get("_sim", 0) >= 0.9), "")
        for so in songs:
            if not so["artist"]:
                so["artist"] = typed
        arts = [{k: v for k, v in a.items() if not k.startswith("_")} for a in arts[:2]]
        items = arts + songs[:6 - len(arts)]
        hit = (time.time(), words, items)
        with _SUGG_LOCK:
            if len(_SUGG) > 400:
                _SUGG.clear()
            _SUGG[key] = hit
    _ts, words, items = hit
    out = []
    for it in items:
        it = dict(it)
        if it["type"] == "artist":
            it["follow"] = artist_followed(user, it["browseId"]) or ""
        out.append(it)
    return {"q": q, "words": words, "items": out}


def job_pick(user, c):
    """Morceau choisi dans les propositions : on prend CE morceau-là."""
    try:
        own = core.already_owned(c.get("artist"), c.get("title"))
        if own:
            FEED.add(user, f"📚 {core._owned_word(own)} : {own.get('artist')} — {own.get('title')}")
            return
        pace.check(user)
        FEED.add(user, tr("⬇️ Téléchargement de « {artist} — {title} »…",
                          artist=c.get('artist'), title=c.get('title')))
        if core.fetch_candidate(user, c):
            FEED.add(user, tr("✅ Ajouté : {artist} — {title}\nIl arrive dans l'application "
                              "d'ici quelques minutes.",
                              artist=c.get('artist'), title=c.get('title')))
        else:
            FEED.add(user, tr("📚 Déjà dans Lyrathek : {artist} — {title}",
                              artist=c.get('artist'), title=c.get('title')))
    except pace.Refused:
        raise
    except Exception as e:
        FEED.add(user, f"❌ {c.get('title')} : {core.fail_reason(str(e))}")


# --- Playlists de fêtes (communes, publiques) ---------------------------------
def fete_owner():
    """Compte Navidrome qui porte les playlists de fêtes (rendues publiques)."""
    for u in [config.HOLIDAY_OWNER, config.NAVIDROME_USER.lower()] + sorted(WEB_ADMINS):
        if u and u in TOKENS.data:
            return u
    return None


def job_fete(owner, key, tag, manual=False):
    """Crée (au besoin) et remplit la playlist de la fête : morceaux de Lyrathek qui
    vont avec + une dizaine de découvertes téléchargées (une fois par an)."""
    f = FT.BY_KEY[key]
    st = FETES.data.get(key) or {}
    if st.get("tag") != tag:                     # nouvelle année : on repart de zéro
        st = {"tag": tag, "pid": None, "final": {}, "tried": {}, "dl": [], "owner": owner}
    FETES.data[key] = st
    songs = lib_songs(owner)
    fresh = False
    if not st.get("pid") or st["pid"] not in nd_playlists(owner):
        st["pid"], _ = pl_make(owner, tr(f["name"]),
                               tr("Playlist commune {msg}, préparée par Lyrathek. Elle "
                                  "disparaît quelques jours après.",
                                  msg=tr(f['msg'])))
        st["owner"], fresh = owner, True
        try:
            user_call(owner, "updatePlaylist", playlistId=st["pid"], public="true")
        except Exception as e:
            print(f"[fêtes] {key} : pas rendue publique ({e})", flush=True)
    with FETES.lock:
        FETES.save()
    fete_fill(key, songs)
    cover_one(st["pid"], key, owner=owner, badge=tag)
    if not st.get("dl_done"):
        try:
            owned = lambda a, t: PL.best_match(a, t, songs) is not None
            cands = FT.deezer_candidates(f, PL._get, owned)
        except Exception as e:
            print(f"[fêtes] Deezer {key} : {e} (je réessaie la nuit prochaine)", flush=True)
            cands = None
        tracks = [(c["artist"], c["title"]) for c in cands or []
                  if _key(c["artist"], c["title"]) not in st["tried"]][:FT.DL_MAX]
        if tracks:
            if manual:
                FEED.add(owner, tr("{name} : je télécharge {n} découverte(s)…",
                                   name=tr(f['name']), n=len(tracks)))
            _download(owner, tracks, st, FT.DL_MAX, tr(f["name"]))
        st["dl_done"] = cands is not None
        with FETES.lock:
            FETES.save()
        fete_fill(key)
    if fresh:
        n = len(st.get("shown") or [])
        for u in list(TOKENS.data):
            FEED.add(u, tr("{name} : nouvelle playlist commune dans l'appli {msg} ({n} "
                           "morceaux, d'autres arrivent). Elle repart quelques jours après.",
                           name=tr(f['name']), msg=tr(f['msg']), n=n))


def fete_fill(key, songs=None):
    """Remet dans la playlist : morceaux qui vont avec + découvertes arrivées."""
    st = FETES.data.get(key) or {}
    owner, pid = st.get("owner"), st.get("pid")
    if not owner or not pid or owner not in TOKENS.data:
        return 0
    f = FT.BY_KEY[key]
    songs = songs if songs is not None else lib_songs(owner)
    top = []
    if f.get("top"):
        top = [x["id"] for x in sorted(songs, key=lambda x: -int(x.get("playCount") or 0))[:30]]
    ids = FT.library_pick(f, songs, top)
    for a, t in (st.get("final") or {}).values():   # découvertes déjà arrivées
        hit = PL.best_match(a, t, songs)
        if hit and hit["id"] not in ids:
            ids.append(hit["id"])
    if ids != st.get("shown"):
        pl_set(owner, pid, ids)
        st["shown"] = ids
        with FETES.lock:
            FETES.save()
    return len(ids)


def fete_tick(today=None):
    """Chaque nuit : crée / met à jour les fêtes en cours, retire les finies."""
    owner = fete_owner()
    if not owner:
        return
    now = time.time()
    live = {f["key"]: tag for f, tag in FT.active(today)}
    for key, st in list(FETES.data.items()):
        if key in live or (st.get("until") or 0) > now or not st.get("pid"):
            continue
        try:
            user_call(st.get("owner") or owner, "deletePlaylist", id=st["pid"])
        except Exception as e:
            print(f"[fêtes] retrait {key} : {e}", flush=True)
        st["pid"], st["shown"] = None, None
        with FETES.lock:
            FETES.save()
    for key, tag in live.items():
        enqueue_lot(owner, job_fete, key, tag)
    for key, st in FETES.data.items():          # forcées depuis l'Admin
        if key not in live and st.get("pid") and (st.get("until") or 0) > now:
            enqueue(owner, lambda _u, k: fete_fill(k), key)


def fetes_view():
    owner, now = fete_owner(), time.time()
    out = []
    for x in FT.upcoming():
        st = FETES.data.get(x["key"]) or {}
        x["live"] = bool(st.get("pid"))
        x["count"] = len(st.get("shown") or [])
        x["forced"] = (st.get("until") or 0) > now
        out.append(x)
    return {"owner": owner, "items": out, "before": FT.DAYS_BEFORE, "after": FT.DAYS_AFTER}


# --- Pochettes des playlists (Navidrome ≥ 0.61 : POST /api/playlist/{id}/image) ---
# Dessinées par playlist_cover.py (Pillow) au style de Lyrathek : constellation en
# symbole pour les playlists de Lyrathek, constellation tirée du nom pour celles
# que les comptes font eux-mêmes. Playlists importées : pochette d'origine.
_NDTOK = {"t": None, "ts": 0, "off": False}


def nd_native(method, path, data=None, headers=None, timeout=30):
    """API native de Navidrome avec le compte admin du site."""
    if not _NDTOK["t"] or time.time() - _NDTOK["ts"] > 1800:
        _NDTOK["t"], _NDTOK["ts"] = nd_admin_token(), time.time()
    req = urllib.request.Request(f"{config.NAVIDROME_URL}{path}", data=data, method=method,
                                 headers={"X-ND-Authorization": f"Bearer {_NDTOK['t']}",
                                          **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    try:
        return json.loads(raw or b"null")
    except ValueError:
        return None


def nd_set_cover(pid, data, ctype="image/jpeg"):
    """Pose l'image sur la playlist (en admin : permis pour toutes les playlists)."""
    if _NDTOK["off"]:
        return False
    bd = "lyra" + secrets.token_hex(8)
    ext = "png" if "png" in ctype else "jpg"
    body = (f"--{bd}\r\nContent-Disposition: form-data; name=\"image\"; "
            f"filename=\"cover.{ext}\"\r\nContent-Type: {ctype}\r\n\r\n").encode() \
        + data + f"\r\n--{bd}--\r\n".encode()
    try:
        nd_native("POST", f"/api/playlist/{pid}/image", body,
                  {"Content-Type": f"multipart/form-data; boundary={bd}"})
        return True
    except urllib.error.HTTPError as e:
        if e.code in (404, 405):
            _NDTOK["off"] = True
            print("[pochettes] Navidrome trop ancien (pochettes de playlists : "
                  "version 0.61 ou plus) -> rien à faire", flush=True)
        else:
            print(f"[pochettes] {pid} : HTTP {e.code}", flush=True)
        return False


def nd_playlist_info(pid):
    try:
        return nd_native("GET", f"/api/playlist/{pid}", timeout=15) or None
    except Exception:
        return None


def nd_cover_md5(pid):
    """Empreinte de la pochette actuelle de la playlist (ou None)."""
    try:
        with _admin_sub("getCoverArt", id=f"pl-{pid}") as r:
            if not (r.headers.get("Content-Type") or "").startswith("image/"):
                return None
            return hashlib.md5(r.read()).hexdigest()
    except Exception:
        return None


def _img_from_url(url):
    req = urllib.request.Request(url, headers={"User-Agent": PL.UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        ctype = (r.headers.get("Content-Type") or "").split(";")[0]
        data = r.read(9 * 1024 * 1024 + 1)
    if not ctype.startswith("image/") or len(data) > 9 * 1024 * 1024:
        raise ValueError(tr("pas une image ({ctype})", ctype=ctype))
    return data, ctype


def _cover_tag(pid):
    v = COVERS.data.get(pid)
    return v if isinstance(v, dict) else ({"tag": v} if v else None)


def _admin_sub(endpoint, **params):
    """Appel Subsonic avec le compte admin du site."""
    q = urllib.parse.urlencode({"u": config.NAVIDROME_USER, "p": "enc:" + config.NAVIDROME_PASSWORD.encode().hex(),
                                "v": "1.16.1", "c": "lyra-web", "f": "json", **params})
    return urllib.request.urlopen(f"{config.NAVIDROME_URL}/rest/{endpoint}?{q}", timeout=20)


def pl_tracks(pid, owner=None):
    """Morceaux d'une playlist : [{art, artist, genre}] (art = id de pochette)."""
    try:
        items = nd_native("GET", f"/api/playlist/{pid}/tracks?_start=0&_end=400") or []
        return [{"art": f"al-{t['albumId']}" if t.get("albumId") else f"mf-{t.get('mediaFileId')}",
                 "artist": t.get("albumArtist") or t.get("artist") or "",
                 "genre": t.get("genre") or ""} for t in items]
    except Exception:
        pass
    if owner and owner in TOKENS.data:
        try:
            pl = user_call(owner, "getPlaylist", id=pid).get("playlist") or {}
            return [{"art": e.get("coverArt") or e.get("albumId"), "artist": e.get("artist") or "",
                     "genre": e.get("genre") or ""} for e in pl.get("entry") or []]
        except Exception:
            pass
    return None


def _pick_art(tracks, n=4):
    """Les pochettes les plus présentes, un artiste différent par case si possible."""
    count, first, who = {}, {}, {}
    for i, t in enumerate(tracks):
        a = t.get("art")
        if not a:
            continue
        count[a] = count.get(a, 0) + 1
        first.setdefault(a, i)
        who.setdefault(a, (t.get("artist") or "").lower())
    order = sorted(count, key=lambda a: (-count[a], first[a]))
    out, seen = [], set()
    for a in order:                              # 1er passage : artistes différents
        if who[a] not in seen:
            out.append(a)
            seen.add(who[a])
        if len(out) == n:
            return out
    for a in order:
        if a not in out:
            out.append(a)
        if len(out) == n:
            break
    return out


def _art_images(arts):
    from PIL import Image
    ims = []
    for a in arts:
        try:
            with _admin_sub("getCoverArt", id=a, size=600) as r:
                if (r.headers.get("Content-Type") or "").startswith("image/"):
                    ims.append(Image.open(io.BytesIO(r.read())).convert("RGB"))
        except Exception:
            continue
    return ims


def cover_one(pid, kind, owner=None, name=None, badge=None):
    """Pose / met à jour la pochette d'une playlist.
    kind : ("url", adresse) playlist importée (une fois) · clé d'une playlist de
    Lyrathek (« top », « noel »…) · "user" pour une playlist faite par un compte.
    Collage des pochettes des morceaux, refait quand le contenu change (au plus
    une fois par jour) ; une pochette posée à la main n'est jamais écrasée."""
    if not pid or _NDTOK["off"]:
        return False
    rec = _cover_tag(pid)
    if rec and rec.get("tag") == "manual":
        return False
    i18n.set_lang(lang_of(owner))
    try:
        if isinstance(kind, tuple):              # playlist importée
            if rec:
                return False
            data, ctype = _img_from_url(kind[1])
            new = {"tag": "source"}
        else:
            tracks = pl_tracks(pid, owner)
            if tracks is None:
                return False
            arts = _pick_art(tracks)
            if not arts:
                return False                     # playlist vide : on attend
            sig = hashlib.md5(json.dumps([kind, name, badge, arts]).encode()).hexdigest()
            if rec and rec.get("sig") == sig:
                return False                     # rien n'a changé
            if rec and time.time() - rec.get("ts", 0) < 86400 and rec.get("name") == name:
                return False                     # contenu changé : au plus 1 fois / jour
            if rec and rec.get("md5"):
                cur = nd_cover_md5(pid)
                if cur and cur != rec["md5"]:    # quelqu'un l'a changée à la main
                    with COVERS.lock:
                        COVERS.data[pid] = {"tag": "manual"}
                        COVERS.save()
                    return False
            ims = _art_images(arts)
            if kind == "user":
                cols = playlist_cover.mood_colors(name or "", [t["genre"] for t in tracks], ims)
                data = playlist_cover.render_mix(ims, name or "Playlist", colors=cols)
            else:
                data = playlist_cover.lyra_mix(kind, ims, badge=badge)
            ctype = "image/jpeg"
            new = {"tag": kind, "sig": sig, "name": name, "ts": time.time(),
                   "md5": hashlib.md5(data).hexdigest()}
        if not nd_set_cover(pid, data, ctype):
            return False
        with COVERS.lock:
            COVERS.data[pid] = new
            COVERS.save()
        print(f"[pochettes] {pid} : {new['tag']}" + (f" « {name} »" if name else ""), flush=True)
        return True
    except Exception as e:
        print(f"[pochettes] {pid} ({kind}) : {e}", flush=True)
        return False


def _user_playlists():
    """Toutes les playlists (API native, vue admin) + celles des comptes
    connectés au site. [{id, name, uploadedImage?, owner?}]"""
    out = {}
    try:
        for p in nd_native("GET", "/api/playlist?_start=0&_end=2000") or []:
            out[p["id"]] = p
    except Exception as e:
        print(f"[pochettes] liste des playlists : {e}", flush=True)
    for user in list(TOKENS.data):
        try:
            for pid, p in nd_playlists(user).items():
                out.setdefault(pid, {"id": pid, "name": p.get("name"), "_sub": True})
                out[pid]["_owner"] = user
        except Exception:
            pass
    return list(out.values())


def covers_pass():
    """Pochettes de toutes les playlists (voir cover_one)."""
    if _NDTOK["off"]:
        return
    lyra = set()
    for user, mine in list(AUTOPL.data.items()):
        for key, pid in (mine or {}).items():
            if pid and pid != "off":
                lyra.add(pid)
                cover_one(pid, key, owner=user)
    wk = datetime.now().isocalendar()[1]
    for user, d in list(DISC.data.items()):
        if d.get("pid"):
            lyra.add(d["pid"])
            if not d.get("off"):
                cover_one(d["pid"], "discover", owner=user, badge=f"S{wk:02d}")
    for key, st in list(FETES.data.items()):
        if st.get("pid"):
            lyra.add(st["pid"])
            cover_one(st["pid"], key, owner=st.get("owner"), badge=st.get("tag"))
    for fid, f in list(FOLLOW.data.items()):
        if not f.get("pid"):
            continue
        lyra.add(f["pid"])
        if f.get("off") or f["pid"] in COVERS.data:
            continue
        if "cover" not in f:
            f["cover"] = PL.source_cover(f)
            with FOLLOW.lock:
                FOLLOW.save()
        if f.get("cover"):
            cover_one(f["pid"], ("url", f["cover"]))
    if _NDTOK["off"]:
        return
    for p in _user_playlists():
        pid, name = p["id"], (p.get("name") or "").strip()
        if pid in lyra:
            continue
        owner = p.get("_owner") or p.get("ownerName")
        if name == PLAYLIST_NAME:
            cover_one(pid, "demandes", owner=owner)
            continue
        if pid not in COVERS.data:
            info = p if not p.get("_sub") else (nd_playlist_info(pid) or {})
            if info.get("uploadedImage"):        # pochette déjà posée à la main
                with COVERS.lock:
                    COVERS.data[pid] = {"tag": "manual"}
                    COVERS.save()
                continue
        cover_one(pid, "user", owner=owner, name=name)


def covers_loop():
    time.sleep(90)
    while True:
        try:
            covers_pass()
        except Exception as e:
            print(f"[pochettes] {e}", flush=True)
        time.sleep(900)


# --- Statistiques d'écoute -------------------------------------------------------
def stats_loop():
    time.sleep(20)
    while True:
        for user in list(TOKENS.data):
            try:
                songs = lib_songs(user)
                if user in TOKENS.data:                  # pas supprimé entre-temps
                    stats.poll(user, songs)
            except Exception as e:
                print(f"[stats] {user} : {e}", flush=True)
        time.sleep(STATS_EVERY)


def stats_view(user, period, who):
    """Mes statistiques, celles d'un compte public, ou celles de tous les comptes publics."""
    public = stats.public_users()
    if who in ("", "me", user):
        who, users = "me", [user]
    elif who == "all":
        users = public
    elif who in public:
        users = [who]
    else:
        raise PermissionError(tr("Ce compte garde ses statistiques pour lui."))
    out = stats.view(users, period)
    others = [u for u in public if u != user]
    if who == "me":
        out["alike"] = stats.alike(user, others)
    else:
        out["recent"] = []                               # l'historique détaillé reste privé
    return {**out, "who": who, "people": others, "public": user in public, "linked": user in TOKENS.data}


# --- Tâches de nuit --------------------------------------------------------------
def nightly():
    """Chaque nuit (LYRA_NIGHT_HOUR) : playlists automatiques,
    resynchro des playlists suivies, puis découvertes (lundi) / leur ménage
    (dans la file, au nom de chaque compte)."""
    tz = config.timezone()
    done = None
    while True:
        time.sleep(60)
        now = datetime.now(tz)
        if now.hour != config.NIGHT_HOUR or done == now.date():
            continue
        done = now.date()
        print("[playlists] tâches de nuit", flush=True)
        try:
            backup.create()
        except Exception as e:
            print(f"[sauvegarde] {e}", flush=True)
        enqueue("", lambda _u: core.purge_pending())
        for user in list(TOKENS.data):
            i18n.set_lang(lang_of(user))
            try:
                auto_playlists(user)
            except Exception as e:
                print(f"[playlists] automatiques {user} : {e}", flush=True)
        try:
            fete_tick()
        except Exception as e:
            print(f"[fêtes] {e}", flush=True)
        for fid, f in list(FOLLOW.data.items()):
            if not f.get("off"):
                enqueue_lot(f["user"], job_playlist_sync, fid)
        for fid, f in list(ARTFOL.data.items()):
            if config.DOWNLOADS and not f.get("off"):
                enqueue_lot(f["user"], job_artist_check, fid)
        # découvertes : chaque lundi (ou tout de suite pour un compte qui n'en a
        # jamais eu) ; les autres nuits, seulement le ménage des anciennes
        for user in list(TOKENS.data):
            d = DISC.data.get(user) or {}
            if d.get("off"):
                continue
            if config.DOWNLOADS and (now.weekday() == 0 or not d.get("week")):
                enqueue_lot(user, job_discover)
            elif d.get("items"):
                enqueue(user, disc_cleanup)


_SHARING = {"ok": None, "ts": 0}


def sharing_on(user):
    """Le partage par lien est-il activé dans Navidrome (ND_ENABLESHARING) ?"""
    if time.time() - _SHARING["ts"] > 600:
        try:
            user_call(user, "getShares")
            _SHARING["ok"] = True
        except Exception:
            _SHARING["ok"] = False
        _SHARING["ts"] = time.time()
    return bool(_SHARING["ok"])


def public_url(url):
    """Le lien rendu par Navidrome pointe sur son adresse locale : on le
    remet sur l'adresse publique (LYRA_LISTEN_URL)."""
    if not config.LISTEN_URL:
        return url
    p = urllib.parse.urlparse(url or "")
    base = urllib.parse.urlparse(config.LISTEN_URL)
    return urllib.parse.urlunparse((base.scheme, base.netloc, p.path, "", p.query, ""))


def pl_owned(user, pid):
    p = nd_playlists(user).get(pid)
    if not p:
        raise PermissionError(tr("playlist introuvable"))
    return p


def playlists_view(user):
    out = []
    for fid, f in FOLLOW.data.items():
        if f["user"] != user or f.get("off"):
            continue
        out.append({"id": fid, "name": f["name"], "source": PL.SOURCES.get(f["source"], f["source"]),
                    "url": f["url"], "found": f.get("found", 0), "total": f.get("total", 0),
                    "synced": core._ago(f.get("synced") or f.get("created"))})
    out.sort(key=lambda x: x["name"].lower())
    auto = [tr(n) for k, n, _ in PL.AUTO if (AUTOPL.data.get(user) or {}).get(k) not in (None, "off")]
    mine, others, sharing = [], [], False
    if user in TOKENS.data:
        try:
            res = user_call(user, "getPlaylists")
            follow_by_pid = {f["pid"]: fid for fid, f in FOLLOW.data.items()
                             if f["user"] == user and not f.get("off")}
            auto_pids = set((AUTOPL.data.get(user) or {}).values())
            auto_pids.add((DISC.data.get(user) or {}).get("pid"))
            for p in (res.get("playlists") or {}).get("playlist") or []:
                item = {"pid": p["id"], "name": p.get("name"), "count": p.get("songCount", 0),
                        "public": bool(p.get("public"))}
                if p.get("owner") in (None, user):
                    item["follow"] = follow_by_pid.get(p["id"])
                    item["auto"] = p["id"] in auto_pids
                    mine.append(item)
                elif p.get("public"):
                    item["owner"] = p.get("owner")
                    others.append(item)
            sharing = sharing_on(user)
        except Exception as e:
            print(f"[playlists] liste {user} : {e}", flush=True)
    mine.sort(key=lambda x: (x["name"] or "").lower())
    others.sort(key=lambda x: (x["owner"] or "", (x["name"] or "").lower()))
    return {"followed": out, "auto": auto, "relogin": user not in TOKENS.data,
            "mine": mine, "others": others, "sharing": sharing, "discover": disc_view(user),
            "artists": artists_view(user)}


# --- Raccourci iPhone : clé personnelle -------------------------------------
def key_of(user):
    return KEYS.data.get(user)


def new_key(user):
    k = "lyra_" + secrets.token_urlsafe(24)
    with KEYS.lock:
        KEYS.data[user] = k
        KEYS.save()
    return k


def user_of_key(k):
    if not k:
        return None
    for user, v in KEYS.data.items():
        if hmac.compare_digest(v, k):
            if WEB_USERS and user not in WEB_USERS:
                return None
            return user
    return None


def added_status(e):
    st = TRACK.data.get(e["id"]) or {}
    if st.get("sid"):
        return "ok"
    if time.time() - e.get("ts", 0) > 3 * 3600:
        return "lost"                            # toujours pas vu après 3 h
    return "wait"


_FAILS = {}                         # ip -> [horodatages des échecs]


def too_many_fails(ip):
    now = time.time()
    lst = [t for t in _FAILS.get(ip, []) if now - t < 900]
    _FAILS[ip] = lst
    return len(lst) >= 8            # 8 échecs / 15 min


# --- Données pour la page ----------------------------------------------------
def _cand_view(c):
    if not c:
        return None
    return {"artist": c.get("artist") or "", "title": c.get("title") or "",
            "album": c.get("album") or "", "cover": c.get("cover") or "",
            "link": core.yt_link(c)}


def feed_view(user):
    pending = core._load_pending()
    out = []
    for it in FEED.items(user):
        pid = None
        btns = []
        for b in it["buttons"]:
            data = b["data"]
            parts = data.split(":")
            cand = None
            if len(parts) >= 2 and parts[0] in ("ok", "no", "pk"):
                pid = parts[1]
                info = pending.get(pid) or {}
                cands = info.get("candidates") or []
                if parts[0] == "pk" and len(parts) == 3:
                    k = int(parts[2])
                    cand = cands[k] if k < len(cands) else None
                elif parts[0] == "ok" and not info.get("predl") and cands:
                    cand = cands[0]
            btns.append({"text": b["text"], "data": data,
                         "cand": _cand_view(cand)})
        active = bool(pid and pid in pending and not it.get("used"))
        choice = any(b["data"][:3] in ("ok:", "no:", "pk:") for b in it["buttons"])
        n_c = len((pending.get(pid) or {}).get("candidates") or []) if pid else 0
        if active and n_c >= 2:
            btns.append({"text": tr("⬇️ Tout prendre ({n_c})", n_c=n_c), "data": f"all:{pid}",
                         "cand": None})
        artist = None
        if it.get("kind") == "artist":
            ex = it.get("extra") or {}
            artist = {"name": ex.get("name"), "cover": ex.get("cover"),
                      "sub": ex.get("sub"), "album": bool(ex.get("album")),
                      "can_title": bool(ex.get("query")),
                      "alts": [a.get("name") for a in ex.get("alts") or []],
                      "follow": (None if ex.get("album") or not _fkey(ex)
                                 else (artist_followed(user, _fkey(ex)) or "")),
                      "channel": bool(ex.get("channel")),
                      "albums": [{k: a.get(k) for k in ("title", "year", "type", "cover")}
                                 for a in ex.get("albums") or []],
                      "tracks": [{k: t.get(k) for k in ("title", "album",
                                  "duration", "owned", "asked", "cover")}
                                 for t in ex.get("tracks") or []]}
        out.append({"id": it["id"], "ts": it["ts"], "text": it["text"],
                    "choice": choice,
                    "kind": it.get("kind", "bot"), "used": it.get("used"),
                    "artist": artist,
                    "buttons": btns if active else [],
                    "pid": pid if active else None})
    return out


def recent_view(user):
    admin = user in WEB_ADMINS
    lst = [e for e in core._load_added() if not e.get("undone")]
    lst = lst[-30:][::-1]
    out = []
    for e in lst:
        mine = e.get("user") == user
        if not (mine or admin):
            continue
        out.append({"id": e["id"], "artist": e.get("artist"),
                    "title": e.get("title"), "ago": core._ago(e["ts"]),
                    "name": e.get("user"), "mine": mine,
                    "status": added_status(e), "sid": (TRACK.data.get(e["id"]) or {}).get("sid")})
    return out[:30]


def downloads_view():
    return {"on": config.DOWNLOADS, "locked": config.fixed("LYRA_DOWNLOADS"),
            "hour": pace.usage(), "total": config.HOURLY_TOTAL, "user": config.HOURLY_USER}


def admin_view():
    """Vue d'ensemble pour les comptes admin (lecture seule)."""
    now, week = time.time(), 7 * 86400
    added = core._load_added()
    pending = core._load_pending()
    try:
        accounts = nd_users()
    except Exception as e:
        print(f"[web] comptes de Navidrome illisibles : {e}", flush=True)
        accounts = {}
    users = set(FEED.data) | {e["user"] for e in added if e.get("user")} | set(accounts)
    out = []
    for u in sorted(users):
        items = FEED.items(u)
        recent = [i for i in items if now - i["ts"] < week]
        mine = [e for e in added if e.get("user") == u and not e.get("undone")]
        out.append({
            "user": u, "can_delete": not protected(u, accounts.get(u)),
            "last": max([i["ts"] for i in items] or [0]),
            "asked": sum(1 for i in recent if i.get("kind") == "me"),
            "added": sum(1 for e in mine if now - e["ts"] < week),
            "fails": sum(1 for i in recent if i["text"].startswith(("❌", "⏱️", "🤷"))),
            "waiting": sum(1 for i in pending.values() if i.get("user") == u),
            "lost": sum(1 for e in mine if added_status(e) == "lost"),
            "playlist": u in TOKENS.data, "shortcut": u in KEYS.data,
            "feed": [{"ts": i["ts"], "kind": i.get("kind"),
                      "text": i["text"][:160]} for i in items[-25:]][::-1]})
    out.sort(key=lambda x: x["last"], reverse=True)
    busy = busy_info("")
    return {"users": out, "queue": WORK.waiting(),
            "running": _STATE["current"], "busy": busy["busy"], "fetes": fetes_view(),
            "downloads": downloads_view(), "updates": updates.view(),
            "backups": backup.listing()}


# --- HTTP --------------------------------------------------------------------
PAGE = Path(__file__).resolve().parent / "web.html"

MANIFEST = {
    "id": "/", "name": "Lyrathek", "short_name": "Lyrathek",
    "start_url": "/", "display": "standalone", "lang": "fr",
    "background_color": "#05060f", "theme_color": "#05060f",
    "icons": [{"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml"},
              {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"},
              {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png"},
              {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png",
               "purpose": "maskable"}],
    # Android (site installé) : « Lyrathek » apparaît dans le menu Partager
    "share_target": {"action": "/partage", "method": "GET",
                     "params": {"title": "title", "text": "text", "url": "url"}},
}
_PNG = {}


def icon_png(size):
    """Icône PNG (étoile de Lyrathek), dessinée une fois sans dépendance."""
    if size in _PNG:
        return _PNG[size]
    import struct
    import zlib
    star = [(50, 14), (57, 39), (82, 46), (57, 53), (50, 78), (43, 53), (18, 46), (43, 39)]

    def inside(x, y):
        c = False
        for (x1, y1), (x2, y2) in zip(star, star[1:] + star[:1]):
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                c = not c
        return c
    bg, fg = (11, 14, 34), (255, 216, 135)
    k = 100 / size
    rows = bytearray()
    for j in range(size):
        rows.append(0)
        for i in range(size):
            hit = sum(inside((i + dx) * k, (j + dy) * k) for dx in (.25, .75) for dy in (.25, .75)) / 4
            rows.extend(round(b + (f - b) * hit) for b, f in zip(bg, fg))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))
    _PNG[size] = png
    return png


def share_text(q):
    """Paramètres du menu Partager -> texte à demander (le lien d'abord)."""
    get = lambda k: (q.get(k) or [""])[0].strip()
    url, text, title = get("url"), get("text"), get("title")
    if url:
        return url
    if re.search(r"https?://", text):
        return text
    return text or title
ICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
        '<rect width="100" height="100" rx="22" fill="#0b0e22"/>'
        '<path d="M50 14l7 25 25 7-25 7-7 25-7-25-25-7 25-7z" fill="#ffd887"/>'
        '</svg>')


class Handler(BaseHTTPRequestHandler):
    server_version = "LyraWeb"

    def log_message(self, fmt, *args):     # journal plus sobre
        if not self.path.startswith(("/api/feed", "/api/preview", "/api/status", "/api/music/")):
            print(f"[web] {self.client_ip()} {fmt % args}", flush=True)

    def client_ip(self):
        """Adresse du visiteur. Les en-têtes de relais ne comptent que si la
        connexion vient d'un relais de confiance (LYRA_TRUSTED_PROXIES)."""
        remote = self.client_address[0]
        try:
            addr = ipaddress.ip_address(remote)
        except ValueError:
            return remote
        addr = getattr(addr, "ipv4_mapped", None) or addr   # ::ffff:a.b.c.d
        if not any(addr in n for n in config.TRUSTED_PROXIES):
            return remote
        cf = (self.headers.get("CF-Connecting-IP") or "").strip()
        if cf:
            return cf
        # Chaque relais AJOUTE à la fin : la dernière valeur est celle écrite
        # par le relais de confiance, les précédentes peuvent être inventées.
        xff = [x.strip() for x in self.headers.get("X-Forwarded-For", "").split(",")
               if x.strip()]
        return xff[-1] if xff else remote

    # -- réponses
    def _send(self, code, body, ctype="application/json; charset=utf-8",
              headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in {"Cache-Control": "no-store", **(headers or {})}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json_body(self, limit=64 * 1024):
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise ValueError(tr("trop gros"))
        return json.loads(self.rfile.read(n) or b"{}")

    def _cookie(self, value, max_age):
        """Cookie de connexion. « Secure » seulement si la page est en HTTPS : sinon
        le navigateur le refuserait sur http://<adresse locale>:8095."""
        https = (self.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip() == "https" \
            or '"https"' in (self.headers.get("CF-Visitor") or "")
        return (f"{COOKIE}={value}; Path=/; Max-Age={max_age}; HttpOnly; "
                f"{'Secure; ' if https else ''}SameSite=Lax")

    def _user(self):
        return read_cookie(self.headers.get("Cookie"))

    def _set_lang(self, user):
        """Langue des réponses : choix du compte, sinon celui fait sur la page
        d'accueil, sinon le réglage de Lyrathek, sinon celle du navigateur."""
        picked = re.search(r"(?:^|;\s*)lyra_lang=(\w\w)", self.headers.get("Cookie") or "")
        i18n.set_lang(lang_of(user) or (picked and picked[1]) or config.LANGUAGE
                      or i18n.from_header(self.headers.get("Accept-Language")))

    def _wrong_address(self, path):
        """Une application de musique réglée sur l'adresse du site au lieu de celle de
        Navidrome : le lui dire, plutôt qu'un simple « échec de connexion »."""
        if path != "/auth/login" and not path.startswith("/rest/"):
            return False
        text = tr("Cette adresse est celle du site Lyrathek. Pour l'application, utilise celle de "
                  "l'onglet Écouter : {url}", url=config.LISTEN_URL or "Navidrome")
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if path == "/auth/login":
            self._send(404, {"error": text})
        elif (q.get("f") or ["xml"])[0].startswith("json"):
            self._send(200, {"subsonic-response": {"status": "failed", "version": "1.16.1",
                                                   "error": {"code": 0, "message": text}}})
        else:
            self._send(200, '<?xml version="1.0" encoding="UTF-8"?>\n<subsonic-response '
                       'xmlns="http://subsonic.org/restapi" status="failed" version="1.16.1">'
                       f'<error code="0" message="{html.escape(text)}"/></subsonic-response>',
                       "text/xml; charset=utf-8")
        return True

    # -- GET
    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        self._set_lang(self._user())
        if self._wrong_address(path):
            return
        if path in ("/", "/index.html"):
            try:
                return self._send(200, i18n.page(PAGE.read_text(encoding="utf-8"))
                                  .replace("{{LISTEN_URL}}", html.escape(config.LISTEN_URL))
                                  .replace("{{PLAYER_URL}}", html.escape(config.PLAYER_URL)),
                                  "text/html; charset=utf-8")
            except FileNotFoundError:
                return self._send(500, "web.html manquant",
                                  "text/plain; charset=utf-8")
        if path == "/api/status":
            return self.api_status()
        if path == "/manifest.webmanifest":
            return self._send(200, {**MANIFEST, "lang": i18n.lang()}, "application/manifest+json")
        if served := files.find(path):
            return self._send(200, *served)
        if path == "/icon.svg":
            return self._send(200, ICON, "image/svg+xml")
        if path in ("/icon-192.png", "/icon-512.png"):
            return self._send(200, icon_png(192 if "192" in path else 512), "image/png")
        if path == "/partage":
            # menu Partager d'Android -> la page d'accueil qui envoie la demande
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            t = share_text(q)[:500]
            loc = "/?partage=" + urllib.parse.quote(t) if t else "/"
            return self._send(303, "", "text/plain; charset=utf-8", {"Location": loc})
        if path == "/api/me":
            user = self._user()
            return self._send(200, {"user": user, "admin": user in WEB_ADMINS,
                                    "shazam": core.shazam_ok(),
                                    "playlist": PLAYLIST_NAME,
                                    "relogin": bool(user) and user not in TOKENS.data,
                                    "signup": config.SIGNUP, "file_max": config.FILE_MAX_MB,
                                    "lang": i18n.lang(),
                                    "mode": (PREFS.data.get(user) or {}).get("mode")
                                            or config.MODE,
                                    "downloads": config.DOWNLOADS})
        user = self._user()
        if not user:
            return self._send(401, {"error": tr("connexion requise")})
        if path == "/api/feed":
            return self._send(200, {"items": feed_view(user),
                                    "queue": busy_info(user)})
        if path == "/api/recent":
            return self._send(200, {"items": recent_view(user)})
        if path == "/api/suggest":
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("q", [""])[0]
            return self._send(200, suggest(user, q))
        if path == "/api/preview":
            return self.api_preview(user)
        if path.startswith("/api/music/"):
            return self.api_music(user, path.removeprefix("/api/music/"))
        if path == "/api/key":
            return self._send(200, {"key": key_of(user)})
        if path == "/api/admin":
            if user not in WEB_ADMINS:
                return self._send(403, {"error": tr("réservé aux admins")})
            return self._send(200, admin_view())
        if path == "/api/admin/backup":
            return self.api_backup_get(user)
        if path == "/api/playlists":
            return self._send(200, playlists_view(user))
        if path == "/api/stats":
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            try:
                return self._send(200, stats_view(user, q.get("period", [""])[0], q.get("who", [""])[0]))
            except PermissionError as e:
                return self._send(403, {"error": str(e)})
        if path in ("/api/admin/invites", "/api/admin/origins"):
            if user not in WEB_ADMINS:
                return self._send(403, {"error": tr("réservé aux admins")})
            return self._send(200, invites_view() if path.endswith("invites") else {"artists": stats.origins()})
        return self._send(404, {"error": tr("introuvable")})

    # -- POST
    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        self._set_lang(self._user())
        if path == "/api/share":
            return self.api_share()
        if path == "/auth/login" or path.startswith("/rest/"):
            self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 64 * 1024))
            self._wrong_address(path)
            return
        # En-tête maison obligatoire : un autre site ne peut pas l'ajouter
        # sans pré-vérification CORS (refusée) -> protège des requêtes forgées.
        if self.headers.get("X-Lyra") != "1":
            return self._send(403, {"error": tr("requête refusée")})
        try:
            if path == "/api/login":
                return self.api_login()
            if path == "/api/signup":
                return self.api_signup()
            if path == "/api/logout":
                return self._send(200, {"ok": True}, headers={
                    "Set-Cookie": self._cookie("", 0)})
            user = self._user()
            if not user:
                return self._send(401, {"error": tr("connexion requise")})
            if path == "/api/send":
                return self.api_send(user)
            if path == "/api/listen":
                return self.api_listen(user)
            if path == "/api/upload":
                return self.api_upload(user)
            if path in ("/api/music/star", "/api/music/heard"):
                b = self._json_body()
                act = player.star if path.endswith("star") else player.heard
                try:
                    act(functools.partial(user_call, user), str(b.get("id") or "")[:100], bool(b.get("on")))
                except (OSError, RuntimeError) as e:
                    return self._music_error(user, e)
                return self._send(200, {"ok": True})
            if path == "/api/prefs":
                b = self._json_body()
                new = {}
                if b.get("lang") in i18n.LANGUAGES:
                    new["lang"] = b["lang"]
                if b.get("mode") in ("simple", "full"):
                    new["mode"] = b["mode"]
                set_pref(user, **new)
                return self._send(200, {"ok": True})
            if path == "/api/stats/public":
                stats.set_public(user, bool(self._json_body().get("on")))
                return self._send(200, {"ok": True})
            if path == "/api/admin/origins":
                if user not in WEB_ADMINS:
                    return self._send(403, {"error": tr("réservé aux admins")})
                b = self._json_body()
                name, country = str(b.get("artist") or "").strip(), str(b.get("country") or "")
                if name not in {a["name"] for a in stats.origins()}:
                    raise ValueError(tr("introuvable"))
                stats.set_country(name, country, manual=True) if country else stats.ask_again(name)
                return self._send(200, {"ok": True})
            if path in ("/api/admin/downloads", "/api/admin/downloads/test"):
                if user not in WEB_ADMINS:
                    return self._send(403, {"error": tr("réservé aux admins")})
                if path.endswith("test"):
                    why = core.test_download()
                    return self._send(200, {"ok": not why, "why": why})
                return self.api_downloads(user, bool(self._json_body().get("on")))
            if path in ("/api/admin/updates", "/api/admin/updates/check", "/api/admin/updates/now"):
                if user not in WEB_ADMINS:
                    return self._send(403, {"error": tr("réservé aux admins")})
                return self.api_updates(user, path.rsplit("/", 1)[1])
            if path in ("/api/admin/backup", "/api/admin/restore"):
                if user not in WEB_ADMINS:
                    return self._send(403, {"error": tr("réservé aux admins")})
                if path.endswith("backup"):
                    backup.create()
                    return self._send(200, {"backups": backup.listing()})
                return self.api_restore(user)
            if path == "/api/action":
                return self.api_action(user)
            if path == "/api/key":
                return self._send(200, {"key": new_key(user)})
            if path == "/api/artist":
                return self.api_artist(user)
            if path == "/api/pick":
                b = self._json_body()
                if b.get("type") == "artist" and b.get("browseId"):
                    name = str(b.get("name") or "")[:100]
                    FEED.add(user, f"🎤 {name}", kind="me")
                    enqueue(user, show_artist, {"name": name, "browseId": str(b["browseId"])[:80],
                                                "cover": b.get("cover"), "typo": False,
                                                "alts": []}, name)
                    return self._send(200, {"ok": True})
                if b.get("type") == "song" and b.get("videoId"):
                    c = {k: (str(b.get(k))[:200] if b.get(k) else None)
                         for k in ("videoId", "title", "artist", "album", "cover")}
                    FEED.add(user, f"🎵 {c['artist'] or ''} — {c['title']}", kind="me")
                    ahead = enqueue(user, job_pick, c)
                    if ahead:
                        FEED.add(user, tr("🕒 En file d'attente ({ahead} demande(s) avant la "
                                          "tienne).",
                                          ahead=ahead))
                    return self._send(200, {"ok": True})
                raise ValueError(tr("proposition inconnue"))
            if path in ("/api/playlists/public", "/api/playlists/share"):
                b = self._json_body()
                pid = str(b.get("pid") or "")
                try:
                    p = pl_owned(user, pid)
                    if path.endswith("public"):
                        on = bool(b.get("on"))
                        user_call(user, "updatePlaylist", playlistId=pid,
                                  public="true" if on else "false")
                        return self._send(200, {"ok": True, "public": on})
                    days = int(b.get("days") or 30)
                    exp = int((time.time() + min(max(days, 1), 365) * 86400) * 1000)
                    res = user_call(user, "createShare", id=pid, expires=exp,
                                    description=f"Playlist « {p['name']} » — Lyrathek")
                    sh = ((res.get("shares") or {}).get("share") or [{}])[0]
                    if not sh.get("url"):
                        raise RuntimeError(tr("Navidrome n'a pas rendu de lien"))
                    return self._send(200, {"url": public_url(sh["url"]), "days": days})
                except PermissionError as e:
                    return self._send(404, {"error": str(e)})
                except Exception as e:
                    msg = str(e)
                    if path.endswith("share") and ("shar" in msg.lower() or "70" in msg):
                        msg = (tr("Le partage par lien n'est pas activé dans Navidrome "
                                  "(ND_ENABLESHARING=true)."))
                    return self._send(502, {"error": msg[:200]})
            if path in ("/api/artists/follow", "/api/artists/cap", "/api/artists/unfollow",
                        "/api/artists/check"):
                b = self._json_body()
                try:
                    cap = int(b.get("cap", 25))
                except (TypeError, ValueError):
                    cap = 25
                if cap not in ART_CAPS:
                    cap = 25
                if path.endswith("follow") and not path.endswith("unfollow"):
                    if b.get("browseId"):                 # depuis les propositions
                        ex = {"name": str(b.get("name") or "")[:100],
                              "browseId": str(b["browseId"])[:80], "cover": b.get("cover")}
                    else:
                        it = FEED.get(user, b.get("id") or "")
                        ex = (it or {}).get("extra") or {}
                    if not _fkey(ex) or ex.get("album") or not ex.get("name"):
                        return self._send(404, {"error": tr("artiste introuvable")})
                    try:
                        fid, fresh = artist_follow(user, ex["name"], ex.get("browseId"),
                                                   ex.get("cover"), cap, ex.get("channel"))
                    except Exception as e:
                        return self._send(502, {"error": f"YouTube : {str(e)[:150]}"})
                    if fresh:
                        limit = tr("{cap} titres max par semaine", cap=cap) if cap else tr("sans limite")
                        FEED.add(user, (
                            tr("🔔 Tu suis {name} : ses prochaines vidéos arriveront toutes "
                               "seules dans Lyrathek ({limit}). Pour son catalogue actuel : « "
                               "Tout prendre ».",
                               name=ex['name'], limit=limit)
                            if ex.get("channel") else
                            tr("🔔 Tu suis {name} : ses prochains albums et singles "
                               "arriveront tout seuls dans Lyrathek ({limit}). Pour son "
                               "catalogue actuel : « Tout prendre ».",
                               name=ex['name'], limit=limit)))
                    return self._send(200, {"ok": True, "id": fid})
                f = ARTFOL.data.get(b.get("fid") or "")
                if not f or f["user"] != user:
                    return self._send(404, {"error": tr("artiste introuvable")})
                with ARTFOL.lock:
                    if path.endswith("unfollow"):
                        f["off"] = time.time()
                    elif path.endswith("cap"):
                        f["cap"] = cap
                    ARTFOL.save()
                if path.endswith("check"):
                    enqueue_lot(user, job_artist_check, b["fid"], True)
                return self._send(200, {"ok": True})
            if path == "/api/playlists/discover":
                enqueue_lot(user, job_discover, True)
                return self._send(200, {"ok": True})
            if path == "/api/admin/fete":
                if user not in WEB_ADMINS:
                    return self._send(403, {"error": tr("réservé aux admins")})
                b = self._json_body()
                key = str(b.get("key") or "")
                if key not in FT.BY_KEY:
                    return self._send(404, {"error": tr("fête inconnue")})
                owner = fete_owner()
                if not owner:
                    return self._send(409, {"error": tr("aucun compte admin connecté au site "
                                                        "(reconnecte-toi une fois)")})
                st = FETES.data.get(key) or {}
                if b.get("stop"):
                    with FETES.lock:
                        st["until"] = 0
                        FETES.data[key] = st
                        FETES.save()
                    fete_tick()
                    return self._send(200, {"ok": True})
                tag = next((x["tag"] for x in FT.upcoming() if x["key"] == key), "")
                with FETES.lock:
                    if st.get("tag") != tag:
                        st = {"tag": tag, "pid": None, "final": {}, "tried": {}, "dl": []}
                    st["until"] = time.time() + 3 * 86400     # gardée 3 jours (essai)
                    FETES.data[key] = st
                    FETES.save()
                enqueue_lot(owner, job_fete, key, tag, True)
                return self._send(200, {"ok": True})
            if path in ("/api/playlists/sync", "/api/playlists/unfollow"):
                fid = self._json_body().get("id") or ""
                f = FOLLOW.data.get(fid)
                if not f or f["user"] != user:
                    return self._send(404, {"error": tr("playlist introuvable")})
                if path.endswith("unfollow"):
                    with FOLLOW.lock:
                        f["off"] = "arrêt demandé"
                        FOLLOW.save()
                    return self._send(200, {"ok": True})
                enqueue_lot(user, job_playlist_sync, fid, True)
                return self._send(200, {"ok": True})
            if path == "/api/admin/users/delete":
                if user not in WEB_ADMINS:
                    return self._send(403, {"error": tr("réservé aux admins")})
                who = str(self._json_body().get("user") or "").strip().lower()
                if not who:
                    raise ValueError(tr("introuvable"))
                try:
                    delete_account(user, who)
                except urllib.error.URLError as e:
                    print(f"[web] suppression de {who} : {e}", flush=True)
                    return self._send(502, {"error": tr("Navidrome n'a pas accepté la demande. "
                                                        "Réessaie dans un instant.")})
                return self._send(200, {"ok": True})
            if path.startswith("/api/admin/invites"):
                if user not in WEB_ADMINS:
                    return self._send(403, {"error": tr("réservé aux admins")})
                b = self._json_body()
                if path == "/api/admin/invites":
                    return self._send(200, invite_create(user, b.get("note"), b.get("days")))
                if path == "/api/admin/invites/revoke":
                    return self._send(200, {"ok": invite_revoke(user, b.get("code"))})
                return self._send(404, {"error": tr("introuvable")})
            if path == "/api/correct":
                return self.api_correct(user)
            if path == "/api/undo":
                return self.api_undo(user)
            if path == "/api/warm":
                warm_choices(user, self._json_body().get("id") or "")
                return self._send(200, {"ok": True})
            if path == "/api/clear":
                FEED.clear(user)
                return self._send(200, {"ok": True})
        except ValueError as e:
            return self._send(400, {"error": str(e)})
        except Exception:
            traceback.print_exc()
            return self._send(500, {"error": tr("erreur serveur")})
        return self._send(404, {"error": tr("introuvable")})

    def api_login(self):
        ip = self.client_ip()
        if too_many_fails(ip):
            return self._send(429, {"error": tr("Trop d'essais. Réessaie dans 15 minutes.")})
        b = self._json_body()
        user = (b.get("user") or "").strip().lower()
        pw = b.get("pass") or ""
        if not user or not pw:
            return self._send(400, {"error": tr("Identifiant et mot de passe requis.")})
        ok = False
        try:
            ok = navidrome_login(user, pw)
        except Exception as e:
            print(f"[web] navidrome injoignable : {e}", flush=True)
            return self._send(502, {"error": tr("Lyrathek ne répond pas, réessaie dans un instant.")})
        if not ok or (WEB_USERS and user not in WEB_USERS):
            _FAILS.setdefault(ip, []).append(time.time())
            return self._send(401, {"error": tr("Identifiant ou mot de passe incorrect.")})
        print(f"[web] connexion : {user}", flush=True)
        if not lang_of(user):                    # pour les messages en arrière-plan
            set_pref(user, lang=i18n.lang())
        cookie = self._cookie(make_cookie(user), SESSION_DAYS * 86400)
        return self._send(200, {"user": user}, headers={"Set-Cookie": cookie})

    def api_signup(self):
        if not config.SIGNUP:
            return self._send(403, {"error": tr("Les inscriptions sont fermées pour le moment.")})
        ip = self.client_ip()
        if too_many_fails(ip):
            return self._send(429, {"error": tr("Trop d'essais. Réessaie dans 15 minutes.")})
        b = self._json_body()
        try:
            err = signup(b.get("code"), b.get("user"), b.get("pass") or "",
                         (b.get("birthday") or "").strip() or None)
        except Exception:
            traceback.print_exc()
            return self._send(502, {"error": tr("La création du compte a échoué côté "
                                                "serveur. Réessaie plus tard.")})
        if err:
            if "code" in err.lower():                # on ne compte que les codes faux
                _FAILS.setdefault(ip, []).append(time.time())
            return self._send(400, {"error": err})
        user = b["user"].strip().lower()
        try:
            navidrome_login(user, b["pass"])         # garde le jeton (playlist)
        except Exception:
            pass
        set_pref(user, lang=i18n.lang())
        welcome(user)
        cookie = self._cookie(make_cookie(user), SESSION_DAYS * 86400)
        return self._send(200, {"user": user}, headers={"Set-Cookie": cookie})

    def api_send(self, user):
        text = (self._json_body().get("text") or "").strip()
        if not text:
            raise ValueError(tr("Écris un titre ou colle un lien."))
        if len(text) > 500:
            raise ValueError(tr("Texte trop long (500 caractères au plus)."))
        FEED.add(user, text, kind="me")
        if not config.DOWNLOADS:
            FEED.add(user, str(pace.Off()))
            return self._send(200, {"ok": True})
        ahead = enqueue(user, job_text, text)
        if ahead:
            FEED.add(user, tr("🕒 En file d'attente ({ahead} demande(s) avant la tienne).",
                              ahead=ahead))
        return self._send(200, {"ok": True})

    def api_listen(self, user):
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            raise ValueError(tr("rien reçu"))
        if n > UPLOAD_MAX:
            return self._send(413, {"error": tr("Fichier trop gros ({upload_max_mb} Mo max).",
                                                upload_max_mb=config.UPLOAD_MAX_MB)})
        ctype = (self.headers.get("Content-Type") or "").lower()
        ext = {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".m4a",
               "audio/mpeg": ".mp3", "audio/wav": ".wav", "audio/x-wav": ".wav",
               "video/mp4": ".mp4", "video/quicktime": ".mov",
               "video/webm": ".webm", "audio/aac": ".aac",
               "audio/x-m4a": ".m4a"}.get(ctype.split(";")[0].strip(), ".bin")
        tmp = self._receive(n, ext)
        FEED.add(user, tr("🎙️ Extrait envoyé"), kind="me")
        ahead = enqueue(user, job_listen, tmp)
        if ahead:
            FEED.add(user, tr("🕒 En file d'attente ({ahead} demande(s) avant la tienne).",
                              ahead=ahead))
        return self._send(200, {"ok": True})

    def api_upload(self, user):
        """Un morceau de la personne, à ranger dans la bibliothèque."""
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        name = Path((q.get("name") or [""])[0].replace("\\", "/")).name[:200]
        ext = Path(name).suffix.lower()
        n = int(self.headers.get("Content-Length") or 0)
        if ext not in OWN_FILES and n <= config.FILE_MAX_MB * 1024 * 1024:
            self._receive(n, ".bin", keep=False)     # lu en entier, sinon la réponse se perd
        if ext not in OWN_FILES:
            raise ValueError(tr("Format non pris en charge. Lyrathek accepte : {names}.",
                                names=", ".join(x[1:].upper() for x in OWN_FILES)))
        if n <= 0:
            raise ValueError(tr("rien reçu"))
        if n > config.FILE_MAX_MB * 1024 * 1024:
            return self._send(413, {"error": tr("Fichier trop gros ({file_max_mb} Mo max).",
                                                file_max_mb=config.FILE_MAX_MB)})
        tmp = self._receive(n, ext)
        FEED.add(user, f"📁 {name}", kind="me")
        enqueue(user, job_add_file, tmp, name)
        return self._send(200, {"ok": True})

    def _receive(self, n, ext, keep=True):
        """Corps de la requête -> fichier temporaire. Un envoi coupé est refusé."""
        fd, tmp = tempfile.mkstemp(prefix="web_", suffix=ext, dir=core.TMPDIR)
        left = n
        with os.fdopen(fd, "wb") as f:
            while left > 0:
                chunk = self.rfile.read(min(65536, left))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        if left or not keep:
            Path(tmp).unlink(missing_ok=True)
        if left:
            raise ValueError(tr("L'envoi a été coupé. Réessaie."))
        return tmp

    def api_status(self):
        """Pour la supervision, sans compte : 200 si tout répond, 503 sinon.
        Ne dit rien de la bibliothèque ni des comptes."""
        up, music = navidrome.answers(), not library.missing()
        ok = up and music
        return self._send(200 if ok else 503, {"status": "ok" if ok else "error", "navidrome": up,
                                               "music": music, "version": __version__})

    def api_backup_get(self, user):
        """Une sauvegarde à garder ailleurs."""
        if user not in WEB_ADMINS:
            return self._send(403, {"error": tr("réservé aux admins")})
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        name = (q.get("name") or [""])[0]
        if name not in [b["name"] for b in backup.listing()]:
            return self._send(404, {"error": tr("introuvable")})
        with open(backup.FOLDER / name, "rb") as f:
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", str(os.fstat(f.fileno()).st_size))
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            shutil.copyfileobj(f, self.wfile)

    def api_restore(self, user):
        """Restaure une sauvegarde du serveur (?name=) ou envoyée, puis relance Lyrathek."""
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        name = (q.get("name") or [""])[0]
        if name:
            if name not in [b["name"] for b in backup.listing()]:
                return self._send(404, {"error": tr("introuvable")})
            backup.restore(backup.FOLDER / name)
        else:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0:
                raise ValueError(tr("rien reçu"))
            if n > backup.MAX_SIZE:
                raise ValueError(tr("Cette sauvegarde est trop grosse."))
            tmp = self._receive(n, ".zip")
            try:
                backup.restore(tmp)
            finally:
                Path(tmp).unlink(missing_ok=True)
        print(f"[web] restauration demandée par {user} : Lyrathek redémarre", flush=True)
        self._send(200, {"ok": True})
        threading.Timer(1, lambda: os.execv(
            sys.executable, [sys.executable, *sys.orig_argv[1:]])).start()

    def _switch(self, key, on):
        """Écrit un réglage oui/non. False : refusé, et la réponse est déjà partie."""
        if config.fixed(key):
            self._send(409, {"error": tr("Ce réglage est imposé par la variable {key} du serveur.", key=key)})
            return False
        try:
            config.save({key: "1" if on else "0"})
        except OSError as e:
            print(f"[web] réglages non écrits : {e}", flush=True)
            self._send(500, {"error": tr("Lyrathek n'a pas le droit d'écrire dans {file}.",
                                         file=config.CONFIG_FILE)})
            return False
        return True

    def api_updates(self, user, what):
        """Mises à jour : réglage, recherche d'une version, demande d'installation."""
        if what == "check":
            try:
                version = updates.latest()
                new = updates.newer(version)
                ready = new and updates.ready(version)
            except OSError as e:
                print(f"[web] dernière version inconnue : {e}", flush=True)
                return self._send(502, {"error": tr("GitHub ne répond pas. Réessaie plus tard.")})
            return self._send(200, {"latest": version, "newer": new, "ready": ready})
        if not updates.view()["can"]:
            return self._send(409, {"error": tr("Lyrathek ne peut pas se mettre à jour tout seul ici.")})
        if what == "now":
            updates.ask()
            print(f"[web] mise à jour demandée par {user}", flush=True)
        else:
            on = bool(self._json_body().get("on"))
            if not self._switch("LYRA_AUTO_UPDATE", on):
                return None
            config.AUTO_UPDATE = on
            print(f"[web] mises à jour automatiques {'activées' if on else 'coupées'} par {user}", flush=True)
        return self._send(200, updates.view())

    def api_downloads(self, user, on):
        """L'administrateur active ou coupe les téléchargements."""
        if not self._switch("LYRA_DOWNLOADS", on):
            return None
        config.DOWNLOADS = on
        print(f"[web] téléchargements {'activés' if on else 'coupés'} par {user}", flush=True)
        return self._send(200, downloads_view())

    def api_preview(self, user):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        got = find_choice(user, (q.get("id") or [""])[0], (q.get("d") or [""])[0])
        if not got:
            return self._send(404, {"error": tr("Proposition expirée.")})
        try:
            path = make_preview(*got)
        except Exception as e:
            print(f"[web] extrait : {str(e)[:200]}", flush=True)
            return self._send(502, {"error": tr("Extrait indisponible.")})
        data = path.read_bytes()
        size = len(data)
        start, end, code = 0, size - 1, 200
        rng = self.headers.get("Range") or ""
        if rng.startswith("bytes="):                 # Safari l'exige
            a_, _, b_ = rng[6:].split(",")[0].partition("-")
            try:
                if a_:
                    start = int(a_)
                    end = min(int(b_), size - 1) if b_ else size - 1
                else:                                # « bytes=-500 »
                    start = max(0, size - int(b_))
                if start > end or start >= size:
                    raise ValueError
                code = 206
            except ValueError:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
        body = data[start:end + 1]
        self.send_response(code)
        self.send_header("Content-Type", "audio/mpeg")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(len(body)))
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Cache-Control", "private, max-age=3600")
        self.end_headers()
        self.wfile.write(body)

    def _music_error(self, user, e):
        if user not in TOKENS.data:                  # jamais eu, ou mot de passe changé
            return self._send(409, {"error": tr("Reconnecte-toi une fois pour écouter ta musique ici."),
                                    "relogin": True})
        print(f"[lecteur] {user} : {str(e)[:200]}", flush=True)
        return self._send(502, {"error": tr("Navidrome ne répond pas, ou ne trouve plus ce morceau.")})

    def api_music(self, user, kind):
        """Le lecteur : une vue de la bibliothèque, une pochette ou le son d'un morceau."""
        q = {k: v[0][:200] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()}
        try:
            if view := player.VIEWS.get(kind):
                return self._send(200, view(functools.partial(user_call, user), q))
            if kind not in ("stream", "cover"):
                return self._send(404, {"error": tr("introuvable")})
            endpoint, params = player.media(kind, q)
            req = urllib.request.Request(user_url(user, endpoint, **params), headers={
                k: self.headers[k] for k in ("Range", "If-Range") if self.headers.get(k)})
            up = urllib.request.urlopen(req, timeout=60)
        except (KeyError, ValueError):
            return self._send(400, {"error": tr("introuvable")})
        except urllib.error.HTTPError as e:
            if e.code != 416:
                return self._music_error(user, e)
            up = e                                   # fin du morceau déjà atteinte
        except (OSError, RuntimeError) as e:
            return self._music_error(user, e)
        with up:
            ctype = up.headers.get("Content-Type") or ""
            wanted = ("image/",) if kind == "cover" else ("audio/", "video/", "application/ogg")
            if up.status != 416 and (not ctype.startswith(wanted) or "svg" in ctype):
                return self._music_error(user, RuntimeError(up.read(300).decode("utf-8", "replace")))
            self.send_response(up.status)
            for k in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges", "ETag", "Last-Modified"):
                if up.headers.get(k):
                    self.send_header(k, up.headers[k])
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "private, max-age=" + ("604800" if kind == "cover" else "3600"))
            self.end_headers()
            try:
                shutil.copyfileobj(up, self.wfile, 64 * 1024)
            except (OSError, http.client.HTTPException):
                self.close_connection = True         # morceau passé, page fermée

    def _own_item(self, user, mid):
        for it in feed_view(user):
            if it["id"] == mid:
                return it
        return None

    def api_action(self, user):
        b = self._json_body()
        it = self._own_item(user, b.get("id"))
        data = b.get("data") or ""
        if not it or data not in {x["data"] for x in it["buttons"]}:
            return self._send(409, {"error": tr("Déjà traité ou expiré.")})
        btn = next(x for x in it["buttons"] if x["data"] == data)
        c = btn.get("cand")
        label = (f"{c['artist']} — {c['title']}" if c and not data.startswith("no:")
                 else btn["text"])
        FEED.mark_used(user, it["id"], label)   # boutons grisés tout de suite
        enqueue(user, job_action, data, it["id"], label)
        return self._send(200, {"ok": True})

    def api_share(self):
        """Raccourci iPhone « Envoyer à Lyrathek » : X-Lyra-Key + {"text": …}."""
        ip = self.client_ip()
        txt = lambda code, m: self._send(code, m, "text/plain; charset=utf-8")
        if too_many_fails(ip):
            return txt(429, tr("⏳ Trop d'essais, réessaie dans 15 minutes."))
        user = user_of_key((self.headers.get("X-Lyra-Key") or "").strip())
        if not user:
            _FAILS.setdefault(ip, []).append(time.time())
            return txt(401, tr("🔑 Clé invalide : recopie-la depuis le site (Mes ajouts → "
                               "Raccourci iPhone)."))
        self._set_lang(user)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(min(n, 16384)).decode("utf-8", "replace")
            ctype = (self.headers.get("Content-Type") or "").lower()
            if "json" in ctype:
                body = json.loads(raw or "{}")
                text = body.get("text") or body.get("url") or ""
                if isinstance(text, list):
                    text = " ".join(str(x) for x in text)
            elif "form" in ctype:
                text = (urllib.parse.parse_qs(raw).get("text") or [""])[0]
            else:
                text = raw
        except Exception:
            return txt(400, tr("❌ Je n'ai pas compris ce qui a été partagé."))
        text = str(text).strip()[:500]
        if not text:
            return txt(400, tr("❌ Rien à demander : partage un lien ou un titre."))
        print(f"[web] raccourci : {user}", flush=True)
        FEED.add(user, f"📱 {text}", kind="me")
        enqueue(user, job_text, text)
        return txt(200, tr("✅ Demandé à Lyrathek ! Ouvre le site pour suivre (ou choisir si "
                           "j'hésite)."))

    def api_artist(self, user):
        b = self._json_body()
        it = FEED.get(user, b.get("id") or "")
        if not it or it.get("kind") != "artist" or it.get("used"):
            return self._send(409, {"error": tr("Déjà traité ou expiré.")})
        ex = it.get("extra") or {}
        tracks = ex.get("tracks") or []
        mode = b.get("mode")
        if mode == "album":
            k = int(b.get("k", -1))
            if not 0 <= k < len(ex.get("albums") or []):
                raise ValueError(tr("album inconnu"))
            FEED.add(user, f"📀 J'ouvre « {ex['albums'][k]['title']} »…")
            enqueue(user, job_album, it["id"], k)
            return self._send(200, {"ok": True})
        if mode == "alt":                         # « Pas lui ? » -> autre artiste
            alts = ex.get("alts") or []
            k = int(b.get("k", -1))
            if not 0 <= k < len(alts):
                raise ValueError(tr("artiste inconnu"))
            FEED.mark_used(user, it["id"], f"→ {alts[k]['name']}")
            others = [a for a in [{"name": ex.get("name"), "browseId": ex.get("browseId"),
                                   "cover": ex.get("cover")}] + alts if a is not alts[k]]
            enqueue(user, show_artist, {**alts[k], "typo": False, "alts": others[:3]},
                    ex.get("query") or alts[k]["name"])
            return self._send(200, {"ok": True})
        if mode == "title":                       # faux positif : c'était un titre
            FEED.mark_used(user, it["id"], tr("Recherche par titre"))
            enqueue(user, job_text, ex.get("query") or "", True)
            return self._send(200, {"ok": True})
        if mode == "all":
            picks = list(range(len(tracks)))
        else:
            picks = sorted({int(k) for k in (b.get("picks") or [])
                            if str(k).isdigit()})
        picks = [k for k in picks if k < len(tracks) and not tracks[k].get("owned")
                 and not tracks[k].get("asked")]
        if not picks:
            raise ValueError(tr("Ces morceaux sont déjà là ou déjà demandés."))
        def _mark(ex):
            for k in picks:
                ex["tracks"][k]["asked"] = True
        FEED.update_extra(user, it["id"], _mark)
        (enqueue_lot if len(picks) > 1 else enqueue)(user, job_artist, it["id"], picks)
        return self._send(200, {"ok": True})

    def api_correct(self, user):
        b = self._json_body()
        it = self._own_item(user, b.get("id"))
        text = (b.get("text") or "").strip()
        if not it or not it.get("pid"):
            return self._send(409, {"error": tr("Déjà traité ou expiré.")})
        if not text or len(text) > 300:
            raise ValueError(tr("titre invalide"))
        FEED.mark_used(user, it["id"], f"✏️ {text}")
        enqueue(user, job_correct, it["pid"], text, it["id"])
        return self._send(200, {"ok": True})

    def api_undo(self, user):
        rid = self._json_body().get("id") or ""
        allowed = {e["id"] for e in recent_view(user)
                   if e["mine"] or user in WEB_ADMINS}
        if rid not in allowed:
            return self._send(403, {"error": tr("Tu ne peux retirer que tes ajouts.")})
        enqueue(user, job_undo, rid)
        return self._send(200, {"ok": True})


def main():
    setup = config.needs_setup()
    bad = config.problems(setup)
    if bad:
        sys.exit("Lyrathek ne peut pas démarrer :\n" + "\n".join(f"  - {x}" for x in bad)
                 + f"\nRéglages lus dans {config.CONFIG_FILE} et dans l'environnement.")
    if setup:
        from . import setup as assistant
        return assistant.main()
    for old in config.TMP_DIR.iterdir():      # restes d'un arrêt en plein téléchargement
        shutil.rmtree(old, ignore_errors=True) if old.is_dir() else old.unlink(missing_ok=True)
    PREVIEW_DIR.mkdir(exist_ok=True)
    purge_previews()
    core.purge_pending()
    library.start()
    WORK.restore((core.handle_spotify, job_text, job_heard, job_pick, job_action, job_correct,
                  job_take_all, job_artist, job_playlist_import, job_playlist_sync,
                  job_artist_check, job_discover, job_fete))
    tasks = [navidrome.first_admin, worker, tracker, nightly, covers_loop, stats_loop]
    if config.ARTIST_COUNTRIES:
        tasks.append(stats.countries_loop)
    for task in tasks:
        threading.Thread(target=task, daemon=True).start()
    print(f"[web] Lyrathek {__version__} sur {config.BIND}:{config.PORT} | "
          f"musique={config.MUSIC_DIR} | "
          f"admins={','.join(sorted(WEB_ADMINS))} | "
          f"Shazam={'oui' if core.shazam_ok() else 'non'} | "
          f"inscription={'oui' if config.SIGNUP else 'non'}", flush=True)
    ThreadingHTTPServer((config.BIND, config.PORT), Handler).serve_forever()
