"""Statistiques d'écoute."""
from .. import stats
from ..i18n import tr
from ..jobs.store import TOKENS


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


def view(site, user):
    q = site.params()
    try:
        return site.send(200, stats_view(user, q.get("period", ""), q.get("who", "")))
    except PermissionError as e:
        return site.send(403, {"error": str(e)})


def set_public(site, user):
    stats.set_public(user, bool(site.json_body().get("on")))
    return site.send(200, {"ok": True})
