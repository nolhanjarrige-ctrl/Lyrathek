"""La file de travail : un seul traitement à la fois (yt-dlp, Shazam…)."""
import json
import subprocess
import threading
import time
import traceback

from .. import i18n
from ..i18n import tr
from ..music import download, pace
from .store import FEED, SAVED, is_gone, lang_of

JOBS = {}                            # nom -> fonction, pour reprendre la file après un redémarrage
FILE_JOBS = set()                    # ceux qui lisent un fichier envoyé, effacé au redémarrage


def job(fn):
    """Déclare un travail de la file : fn(compte, *arguments). À mettre sur toute fonction donnée à
    enqueue() ou enqueue_lot(). Son nom et ses arguments (en JSON) sont écrits dans queue.json : renommer
    un travail ferait perdre ceux qui attendent pendant la mise à jour."""
    if JOBS.setdefault(fn.__name__, fn) is not fn:
        raise ValueError(f"deux travaux s'appellent {fn.__name__}")
    return fn


def file_job(fn):
    """Comme @job, pour un travail sur un fichier envoyé : il n'est pas repris après un
    redémarrage (le fichier n'est plus là), et la personne en est prévenue."""
    FILE_JOBS.add(fn.__name__)
    return job(fn)


class Work:
    """Deux files : les demandes courtes, puis les gros lots. Une demande remise à
    plus tard (limite horaire) retourne d'elle-même dans la première."""
    def __init__(self):
        self.cond = threading.Condition()
        self.short, self.lots, self.later = [], [], []
        self.lot = self.doing = None             # gros lot et demande courte en cours

    def put(self, job, lot=False):
        with self.cond:
            (self.lots if lot else self.short).append(job)
            self.cond.notify()
            self._save()

    def postpone(self, job, until):
        with self.cond:
            self.later.append((until, job))
            if job is self.doing:
                self.doing = None
            self.cond.notify()
            self._save()

    def finished(self, job):
        with self.cond:
            if job is self.lot:
                self.lot = None
            if job is self.doing:
                self.doing = None
            self._save()

    def _save(self):
        """Tout ce qui attend ou est en cours survit à un redémarrage. Refaire un travail
        interrompu est sans danger : ce qui est rangé est sauté."""
        def rows(doing, waiting):
            return [[u, f.__name__, a] for u, f, a in ([doing] if doing else []) + waiting]
        data = json.loads(json.dumps(
            {"short": rows(self.doing, self.short), "lots": rows(self.lot, self.lots),
             "later": [[t, u, f.__name__, a] for t, (u, f, a) in self.later]}, default=str))
        if data != SAVED.data:
            SAVED.data = data
            SAVED.save()

    def forget(self, user):
        """Retire tout ce qu'un compte attendait."""
        with self.cond:
            self.short = [j for j in self.short if j[0] != user]
            self.lots = [j for j in self.lots if j[0] != user]
            self.later = [x for x in self.later if x[1][0] != user]
            self._save()

    def restore(self, known=JOBS):
        """Remet dans la file ce qui attendait avant le redémarrage (« short » manque dans les
        fichiers écrits jusqu'à la version 0.4.1)."""
        told = set()
        for u, name, args in SAVED.data.get("short") or []:
            if name in FILE_JOBS:
                told.add(u)
            elif name in known:
                self.short.append((u, known[name], args))
        for u, name, args in SAVED.data.get("lots") or []:
            if name in known:
                self.lots.append((u, known[name], args))
        for until, u, name, args in SAVED.data.get("later") or []:
            if name in known:
                self.later.append((until, (u, known[name], args)))
        for u in told:
            with i18n.speaking(lang_of(u)):
                FEED.add(u, tr("⚠️ Lyrathek a redémarré avant d'avoir traité ce que tu as envoyé "
                               "(son ou fichier). Renvoie-le."))
        with self.cond:
            self._save()

    def get(self, lots=True, until=None):
        """(travail, gros lot ?) ; None si rien n'est arrivé avant l'heure `until`."""
        with self.cond:
            while True:
                now = time.time()
                due = [x for x in self.later if x[0] <= now]
                self.later = [x for x in self.later if x[0] > now]
                self.short += [job for _, job in due]
                if self.short:
                    self.doing = self.short.pop(0)
                    self._save()
                    return self.doing, False
                if lots and self.lots:
                    self.lot = self.lots.pop(0)
                    self._save()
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
# Le travail en cours : son compte, si c'est un gros lot, l'heure de fin de sa pause et le
# message qui l'annonce, où il en est ({label, done, total}, ou None s'il ne le dit pas)
STATE = {"current": None, "lot": False, "pause": None, "note": None, "progress": None}


def progress(label, done, total):
    """Un travail dit où il en est : la page « Demandes » le montre."""
    STATE["progress"] = {"label": label, "done": done, "total": total}


def enqueue(user, fn, *args):
    """Demande courte. Renvoie le nombre de demandes qui passent avant elle."""
    ahead = len(WORK.short) + (1 if STATE["current"] is not None and not STATE["lot"] else 0)
    WORK.put((user, fn, args))
    return ahead


def enqueue_lot(user, fn, *args):
    """Gros lot : passe après les demandes courtes, et au rythme de pace.py."""
    WORK.put((user, fn, args), lot=True)


def run_job(job, lot):
    user, fn, args = job
    before = dict(STATE)                        # le lot qu'une demande courte interrompt
    STATE.update(current=user, lot=lot, pause=None, note=None, progress=None)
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
            FEED.add(user, tr("❌ Échec : {why}", why=download.fail_reason(str(e))))
        finally:
            STATE.update(before)
            WORK.finished(job)


def worker():
    while True:
        run_job(*WORK.get())


def lot_wait(until, pause):
    """Attente d'un gros lot : les demandes courtes passent pendant ce temps."""
    if pause:
        STATE["pause"] = until
        # Un seul message par lot, remplacé à chaque pause : une fois la limite horaire atteinte,
        # chaque morceau attend, et le fil ne garde que 60 messages.
        STATE["note"] = FEED.add(
            STATE["current"], tr("☕ Pause jusqu'à {time}, pour ne pas télécharger trop vite. "
                                 "La suite reprend toute seule.", time=pace.clock(until)),
            replace=STATE["note"])
    while (work := WORK.get(lots=False, until=until)) is not None:
        run_job(*work)
    STATE["pause"] = None


pace.set_idle(lot_wait)
pace.set_stopped(is_gone)            # compte supprimé : son lot en cours s'arrête au morceau suivant


def busy_info(user):
    mine = STATE["current"] == user
    waiting = WORK.waiting(user)
    pause = STATE["pause"] if mine else None
    return {"running": mine and not pause, "waiting": waiting,
            "pause": pace.clock(pause) if pause else None, "progress": STATE["progress"] if mine else None,
            "busy": STATE["current"] is not None or WORK.waiting() > 0}
