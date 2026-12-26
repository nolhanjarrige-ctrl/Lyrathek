"""Les tâches de nuit."""
import time
from datetime import datetime

from .. import backup, config, i18n
from ..music import pending
from . import artist_follow, discoveries, holidays, playlists_auto, playlists_follow
from .store import ARTFOL, DISC, FOLLOW, TOKENS, lang_of
from .work import enqueue, enqueue_lot, job


@job
def job_purge_pending(_user):
    pending.purge_pending()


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
        # découvertes : chaque lundi (ou tout de suite pour un compte qui n'en a
        # jamais eu) ; les autres nuits, seulement le ménage des anciennes
        for user in list(TOKENS.data):
            d = DISC.data.get(user) or {}
            if d.get("off"):
                continue
            if config.DOWNLOADS and (now.weekday() == 0 or not d.get("week")):
                enqueue_lot(user, discoveries.job_discover)
            elif d.get("items"):
                enqueue(user, discoveries.disc_cleanup)
