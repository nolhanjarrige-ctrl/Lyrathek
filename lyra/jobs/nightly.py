"""Les tâches de nuit."""
import time
from datetime import datetime

from .. import backup, config, i18n
from ..music import history, pending, style
from . import arrivals, artist_follow, discoveries, holidays, playlists_auto, playlists_follow
from .store import ARTFOL, DISC, FOLLOW, NIGHT, TOKENS, lang_of, this_week
from .work import enqueue, enqueue_lot, job


@job
def job_purge_pending(_user):
    pending.purge_pending()


@job
def job_learn_sounds(_user):
    history.learn_sounds()


def is_due(now):
    """Faut-il faire maintenant les tâches de nuit ? À LYRA_NIGHT_HOUR, une fois par jour ; plus
    tard dans la journée si le serveur était éteint, ou si l'heure d'été a sauté cette heure-là."""
    done = NIGHT.data.get("done")
    if done == str(now.date()):
        return False
    return now.hour >= config.NIGHT_HOUR if done else now.hour == config.NIGHT_HOUR


def run_night(now):
    """Une nuit : sauvegarde, playlists automatiques, resynchro des playlists suivies, puis
    découvertes de la semaine ou leur ménage (dans la file, au nom de chaque compte)."""
    print("[playlists] tâches de nuit", flush=True)
    for what, do in (("sauvegarde", backup.create), ("suivi", arrivals.prune), ("style", style.refresh)):
        try:
            do()
        except Exception as e:
            print(f"[{what}] {e}", flush=True)
    enqueue("", job_purge_pending)
    for user in list(TOKENS.data):
        i18n.set_lang(lang_of(user))
        try:
            playlists_auto.auto_playlists(user)
        except Exception as e:
            print(f"[playlists] automatiques {user} : {e}", flush=True)
    try:
        holidays.fete_tick()
    except Exception as e:
        print(f"[fêtes] {e}", flush=True)
    for fid, f in list(FOLLOW.data.items()):
        if not f.get("off"):
            enqueue_lot(f["user"], playlists_follow.job_playlist_sync, fid)
    for fid, f in list(ARTFOL.data.items()):
        if config.DOWNLOADS and not f.get("off"):
            enqueue_lot(f["user"], artist_follow.job_artist_check, fid)
    # découvertes : la première nuit de la semaine où c'est possible ; les autres,
    # seulement le ménage des anciennes
    for user in list(TOKENS.data):
        d = DISC.data.get(user) or {}
        if d.get("off"):
            continue
        if config.DOWNLOADS and d.get("done") != this_week(now):
            enqueue_lot(user, discoveries.job_discover)
        elif d.get("items"):
            enqueue(user, discoveries.disc_cleanup)
    enqueue_lot("", job_learn_sounds)


def nightly():
    tz = config.timezone()
    while True:
        time.sleep(60)
        now = datetime.now(tz)
        if is_due(now):
            with NIGHT.lock:                     # noté avant : un redémarrage ne refait pas tout
                NIGHT.data["done"] = str(now.date())
                NIGHT.save()
            run_night(now)
