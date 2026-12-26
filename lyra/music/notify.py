"""Messages à la personne. Ce paquet ne connaît pas le site : app.py lui branche le fil de messages."""


_NOTIFIER = {"fn": None}


def set_notifier(fn):
    """fn(compte, texte, boutons) : boutons = [{"text", "data"}] ou None."""
    _NOTIFIER["fn"] = fn


def send(user, text, buttons=None):
    if _NOTIFIER["fn"]:
        return _NOTIFIER["fn"](user, text, buttons)
    print(f"[{user}] {text}", flush=True)
    return None
