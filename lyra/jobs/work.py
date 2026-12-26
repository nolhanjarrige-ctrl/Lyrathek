"""La file de travail : un seul traitement à la fois (yt-dlp, Shazam…)."""
import json
import subprocess
import threading
import time
import traceback

from .. import i18n
from ..i18n import tr
from ..music import download, pace
from .store import FEED, SAVED, lang_of

JOBS = {}                            # nom -> fonction, pour reprendre la file après un redémarrage


def job(fn):
    """Déclare un travail de la file : fn(compte, *arguments). À mettre sur toute fonction donnée à
    enqueue() ou enqueue_lot(). Son nom et ses arguments (en JSON) sont écrits dans queue.json : renommer
    un travail ferait perdre ceux qui attendent pendant la mise à jour."""
    if JOBS.setdefault(fn.__name__, fn) is not fn:
        raise ValueError(f"deux travaux s'appellent {fn.__name__}")
    return fn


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
        rows = {"lots": [[u, f.__name__, a] for u, f, a in jobs],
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

    def restore(self, known=JOBS):
        """Remet dans la file ce qui attendait avant le redémarrage."""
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
# Le travail en cours : son compte, si c'est un gros lot, et l'heure de fin de sa pause
STATE = {"current": None, "lot": False, "pause": None}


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
    STATE.update(current=user, lot=lot, pause=None)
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
        FEED.add(STATE["current"], tr("☕ Pause jusqu'à {time}, pour ne pas télécharger trop vite. "
                                      "La suite reprend toute seule.", time=pace.clock(until)))
    while (work := WORK.get(lots=False, until=until)) is not None:
        run_job(*work)
    STATE["pause"] = None


pace.set_idle(lot_wait)


def busy_info(user):
    mine = STATE["current"] == user
    waiting = WORK.waiting(user)
    pause = STATE["pause"] if mine else None
    return {"running": mine and not pause, "waiting": waiting,
            "pause": pace.clock(pause) if pause else None,
            "busy": STATE["current"] is not None or WORK.waiting() > 0}
