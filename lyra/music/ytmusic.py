"""Le client YouTube Music, partagé par tous."""
import threading
import time

_YTM = {"client": None, "tried": 0.0}
_YTM_LOCK = threading.Lock()


def ytm():
    """Client YouTube Music (recherche publique, sans compte), ou None si le
    service ne répond pas : on réessaie au plus une fois par minute."""
    with _YTM_LOCK:
        if _YTM["client"] is None and time.time() - _YTM["tried"] > 60:
            _YTM["tried"] = time.time()
            try:
                from ytmusicapi import YTMusic
                _YTM["client"] = YTMusic()
            except Exception as e:
                print(f"[lyra] YouTube Music indisponible ({e}) -> iTunes / Deezer "
                      "seuls pour l'instant", flush=True)
        return _YTM["client"]
