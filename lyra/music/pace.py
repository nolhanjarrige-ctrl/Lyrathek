"""Le rythme des téléchargements.

Lyrathek sert un usage personnel : il ne télécharge rien tant que l'administrateur
ne l'a pas activé (LYRA_DOWNLOADS), puis il reste lent exprès.

  - morceau seul : LYRA_HOURLY_USER par heure et par compte ;
  - tout Lyrathek    : LYRA_HOURLY_TOTAL par heure ;
  - gros lot     : quelques secondes entre deux morceaux, et une pause de 5 à
                   15 minutes tous les 10 à 20 morceaux. Pendant ces attentes,
                   les morceaux seuls passent devant.

La file (jobs/work.py) dit si le travail en cours est un lot (`batch`) et comment
occuper une attente (`set_idle`).
"""
import random
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime

from .. import config
from ..i18n import tr

HOUR = 3600
GAP = (3, 9)                         # s entre deux morceaux d'un lot
PAUSE = (300, 900)                   # s de pause…
PAUSE_EVERY = (10, 20)               # … tous les tant de morceaux
FORGET = 1800                        # s sans lot : on repart d'un compte neuf

_LOCK = threading.Lock()
_DONE = []                           # [(heure, compte, morceau seul)] de la dernière heure
_LOT = {"since": 0, "next": random.randint(*PAUSE_EVERY), "last": 0.0, "gap": False}
_BATCH = ContextVar("lyra_batch", default=False)
_IDLE = {"fn": lambda until, pause: time.sleep(max(0, until - time.time()))}
_STOPPED = {"fn": lambda user: False}


class Refused(Exception):
    """Pas de téléchargement maintenant ; le texte s'adresse à la personne."""


class Off(Refused):
    def __init__(self):
        super().__init__(tr("🔒 Les téléchargements ne sont pas activés. La personne qui gère Lyrathek "
                            "peut les activer dans l'onglet Admin."))


class Stopped(Refused):
    """Le compte n'existe plus : personne n'attend la suite."""


class Later(Refused):
    def __init__(self, until, everyone):
        self.until = until
        why = (tr("Lyrathek a atteint sa limite de {n} morceaux par heure", n=config.HOURLY_TOTAL)
               if everyone else
               tr("Tu as atteint la limite de {n} morceaux par heure", n=config.HOURLY_USER))
        super().__init__(tr("🕒 {why} : ta demande est gardée et repart toute seule vers {time}.",
                            why=why, time=clock(until)))


def clock(ts):
    return datetime.fromtimestamp(ts, config.timezone()).strftime("%H:%M")


def set_idle(fn):
    """fn(jusqu'à, longue pause ?) : ce qu'on fait pendant une attente d'un lot."""
    _IDLE["fn"] = fn


def set_stopped(fn):
    """fn(compte) : vrai s'il ne faut plus rien télécharger pour lui."""
    _STOPPED["fn"] = fn


@contextmanager
def batch(on=True):
    token = _BATCH.set(on)
    try:
        yield
    finally:
        _BATCH.reset(token)


def allowed():
    if not config.DOWNLOADS:
        raise Off()


def _free_at(user):
    """(heure à partir de laquelle un téléchargement est permis, limite commune ?)."""
    now = time.time()
    _DONE[:] = [d for d in _DONE if now - d[0] < HOUR]
    if len(_DONE) >= config.HOURLY_TOTAL:
        return _DONE[-config.HOURLY_TOTAL][0] + HOUR, True
    if not _BATCH.get():
        mine = [d for d in _DONE if d[1] == user and d[2]]
        if len(mine) >= config.HOURLY_USER:
            return mine[-config.HOURLY_USER][0] + HOUR, False
    return 0, False


def check(user):
    """Lève Refused si un téléchargement ne peut pas partir maintenant."""
    allowed()
    if not _BATCH.get():
        with _LOCK:
            until, everyone = _free_at(user)
        if until:
            raise Later(until, everyone)


def take(user):
    """Compte un téléchargement. Limite atteinte : un lot attend ici, un morceau
    seul lève Later. Un essai raté compte aussi, la source l'a vu passer."""
    while True:
        allowed()
        if _STOPPED["fn"](user):
            raise Stopped()
        with _LOCK:
            until, everyone = _free_at(user)
            if not until:
                _DONE.append((time.time(), user, not _BATCH.get()))
                if _BATCH.get():
                    _LOT.update(since=_LOT["since"] + 1, last=time.time(), gap=True)
                return
        if not _BATCH.get():
            raise Later(until, everyone)
        _IDLE["fn"](until, True)


def between():
    """À appeler avant chaque morceau d'un lot : l'attente qui suit le précédent
    (aucune s'il n'a rien téléchargé)."""
    if not _BATCH.get():
        return
    with _LOCK:
        if time.time() - _LOT["last"] > FORGET:
            _LOT.update(since=0, gap=False)
        if not _LOT["gap"]:
            return
        _LOT["gap"] = False
        pause = _LOT["since"] >= _LOT["next"]
        if pause:
            _LOT.update(since=0, next=random.randint(*PAUSE_EVERY))
    _IDLE["fn"](time.time() + random.uniform(*(PAUSE if pause else GAP)), pause)


def usage():
    """Pour l'Admin : morceaux de la dernière heure."""
    with _LOCK:
        now = time.time()
        return sum(1 for d in _DONE if now - d[0] < HOUR)
