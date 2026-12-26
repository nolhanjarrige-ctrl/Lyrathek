"""Relevé régulier des écoutes de chaque compte (stats.py)."""
import time

from .. import stats
from . import user_library
from .store import TOKENS

STATS_EVERY = 600                    # s entre deux relevés des écoutes


def stats_loop():
    time.sleep(20)
    while True:
        for user in list(TOKENS.data):
            try:
                songs = user_library.lib_songs(user)
                if user in TOKENS.data:                  # pas supprimé entre-temps
                    stats.poll(user, songs)
            except Exception as e:
                print(f"[stats] {user} : {e}", flush=True)
        time.sleep(STATS_EVERY)
