"""Les morceaux en attente (pending.json) : pas sûr, la personne choisit, valide ou jette."""
import secrets
import shutil
import subprocess
import time
from pathlib import Path

from .. import config
from ..i18n import mark, tr
from . import download, filing, history, identify, notify, owned, pace
from .jsonfile import JsonFile

PENDING_DIR = config.DATA_DIR / "pending"
PENDING_FILE = config.DATA_DIR / "pending.json"


_FILE = JsonFile(PENDING_FILE, dict)
load_pending = _FILE.load


def purge_pending():
    """Supprime les quarantaines trop vieilles (fichier + entrée)."""
    now = time.time()
    for pid, info in load_pending().items():
        if now - info.get("ts", now) > config.PENDING_DAYS * 86400:
            drop_pending(pid)


_DIGITS = ["1️⃣", "2️⃣", "3️⃣"]


def buttons(pid, info):
    """Les réponses possibles à une demande en attente."""
    n = len(info["candidates"][:3])
    if info.get("predl"):
        return ([{"text": _DIGITS[i], "data": f"pk:{pid}:{i}"} for i in range(n)]
                + [{"text": tr("🗑 Aucun"), "data": f"no:{pid}"}])
    return ([{"text": tr("✅ Valider"), "data": f"ok:{pid}"}, {"text": tr("🗑 Jeter"), "data": f"no:{pid}"}]
            + [{"text": _DIGITS[i - 1], "data": f"pk:{pid}:{i}"} for i in range(1, n)])


def _wait(info):
    """Met une demande en attente. Renvoie ses boutons."""
    pid = secrets.token_hex(4)
    info["ts"] = time.time()
    with _FILE.edit() as d:
        d[pid] = info
    return buttons(pid, info)


def keep_failed(pid, failed):
    """« Tout prendre » a raté pour ces candidats : eux seuls restent à prendre, avec le
    fichier déjà téléchargé s'il est encore là. Renvoie les boutons pour réessayer."""
    with _FILE.edit() as d:
        info = d.get(pid)
        if not info:
            return None
        first = (info.get("candidates") or [None])[0]
        info["candidates"] = [filing.flat(c) for c in failed]
        if not (info.get("path") and Path(info["path"]).exists() and info["candidates"][0] == first):
            if info.get("path"):
                Path(info["path"]).unlink(missing_ok=True)
            info.update(path=None, predl=True)
        return buttons(pid, info)


def set_meta(pid, meta):
    with _FILE.edit() as d:
        if pid in d:                             # compte supprimé entre-temps : rien à garder
            d[pid]["meta"] = filing.flat(meta)


def quarantine(user, mp3, meta):
    """Déplace le mp3 en quarantaine locale et envoie la demande de validation,
    avec le LIEN du morceau choisi + une courte liste d'alternatives cliquables.
    Rien n'entre dans la biblio tant que l'utilisateur n'a pas tranché."""
    PENDING_DIR.mkdir(parents=True, exist_ok=True)
    dest = PENDING_DIR / f"{secrets.token_hex(4)}.mp3"
    shutil.move(str(mp3), str(dest))

    cands = meta.get("candidates") or [meta]
    sel = cands[0]
    alts = cands[1:3]

    lines = [tr("⚠️ Pas totalement sûr (confiance {conf}%).", conf=meta.get('conf', 0)),
             "J'ai choisi :",
             f"🎵 {sel.get('artist') or '?'} — {sel.get('title') or '?'}",
             f"🔗 {identify.yt_link(sel)}"]
    if alts:
        lines.append("")
        lines.append(tr("Autres possibilités :"))
        for i, c in enumerate(alts):
            lines.append(f"{_DIGITS[i]} {c.get('artist') or '?'} — "
                         f"{c.get('title') or '?'}")
            lines.append(f"      🔗 {identify.yt_link(c)}")
    lines += ["", tr("• ✅ valider mon choix")]
    if alts:
        digits = " ".join(_DIGITS[:len(alts)])
        lines.append(tr("• {digits} prendre une autre version", digits=digits))
    lines += [tr("• ou écris le bon titre (ex. « Artiste - Titre »)"),
              tr("• 🗑 jeter")]
    notify.send(user, "\n".join(lines),
                _wait({"path": str(dest), "user": user, "meta": filing.flat(meta),
                       "candidates": [filing.flat(c) for c in cands]}))


def ask_choice(user, meta):
    """Pas sûr ET rien de téléchargé : on propose les candidats en boutons et on
    ne télécharge QUE celui que l'utilisateur choisit (pas de double
    téléchargement, pas de fichier orphelin en quarantaine)."""
    cands = meta.get("candidates") or [meta]
    lines = [tr("🤔 Pas sûr (confiance {conf}%). C'est lequel ?", conf=meta.get('conf', 0)), ""]
    for i, c in enumerate(cands[:3]):
        kind = owned.taste_kind(c.get("artist"))
        mark = {"lb": " ⭐", "lib": " 📚"}.get(kind, "")
        if owned.already_owned(c.get("artist"), c.get("title")):
            mark += tr("  ✅ déjà dans Lyrathek")
        lines.append(f"{_DIGITS[i]} {c.get('artist') or '?'} — {c.get('title') or '?'}{mark}")
        lines.append(f"      🔗 {identify.yt_link(c)}")
    lines += ["", tr("• touche le bon numéro"),
              tr("• ou écris « Artiste - Titre »"),
              tr("• 🗑 aucun"), tr("⭐ tu l'écoutes · 📚 artiste dans ta biblio · ✅ morceau "
                                   "déjà là")]
    notify.send(user, "\n".join(lines),
                _wait({"path": None, "predl": True, "user": user, "meta": filing.flat(meta),
                       "candidates": [filing.flat(c) for c in cands[:3]]}))


def keep_sound(path):
    """Garde le début d'un extrait pour le comparer plus tard. Renvoie son chemin, ou None."""
    PENDING_DIR.mkdir(parents=True, exist_ok=True)
    dest = PENDING_DIR / f"{secrets.token_hex(4)}.mp3"
    p = subprocess.run(["ffmpeg", "-v", "error", "-y", "-t", "60", "-i", str(path), "-vn", "-ac", "1",
                        "-b:a", "128k", str(dest)], capture_output=True, timeout=60)
    if p.returncode or not dest.exists():
        dest.unlink(missing_ok=True)
        return None
    return str(dest)


def ask_hint(user, sound, close=()):
    """Son inconnu : la personne choisit une version proche, ou écrit un indice. `sound`
    (keep_sound) sera alors comparé aux résultats (pipeline.correct_pending)."""
    cands = [filing.flat(c) for c in close][:3]
    if cands:
        lines = [tr("🤔 Je n'ai pas trouvé exactement ce son. Le plus proche :"), ""]
        for i, c in enumerate(cands):
            lines += [f"{_DIGITS[i]} {c.get('artist') or '?'} — {c.get('title') or '?'}",
                      f"      🔗 {identify.yt_link(c)}"]
        lines.append("")
    else:
        lines = [tr("🤷 Je n'ai pas reconnu ce son.")]
    lines.append(tr("Écris ce que tu sais : le DJ, des paroles, « funk », « remix »… Je comparerai les "
                    "résultats avec ton extrait."))
    notify.send(user, "\n".join(lines),
                _wait({"path": None, "predl": True, "user": user, "meta": {}, "sound": sound,
                       "candidates": cands}))


def drop_pending(pid):
    """Oublie une demande en attente et efface ses fichiers. Renvoie sa fiche."""
    with _FILE.edit() as d:
        info = d.pop(pid, None)
    for name in ("path", "sound"):
        if info and info.get(name):
            Path(info[name]).unlink(missing_ok=True)
    return info


GONE = mark("⚠️ Ce morceau n'est plus en attente.")


def pick_pending(user, pid, idx):
    """La personne a choisi une version : on télécharge celle-là, on la tague et
    on la range (un fichier en attente est l'audio du 1er choix, pas de celui-ci)."""
    info = load_pending().get(pid)
    cands = (info or {}).get("candidates") or []
    if not 0 <= idx < len(cands):
        notify.send(user, tr(GONE))
        return
    c = cands[idx]
    own = owned.already_owned(c.get("artist"), c.get("title"))
    if own:
        drop_pending(pid)
        notify.send(user, f"📚 {owned.owned_word(own)} : {own.get('artist')} — {own.get('title')}")
        return
    label = f"{c.get('artist') or ''} — {c.get('title') or ''}"
    pace.check(user)
    notify.send(user, tr("⬇️ Je récupère : {label}…", label=label))
    try:
        new = filing.fetch_candidate(user, c)
    except pace.Refused:
        raise
    except Exception as e:
        notify.send(user, tr("❌ Échec : {why}", why=download.fail_reason(str(e))), buttons(pid, info))
        return
    drop_pending(pid)
    notify.send(user, tr("✅ Rangé : {label}", label=label) if new else tr("📚 Déjà dans Lyrathek : {label}", label=label))


def validate_pending(user, pid):
    """La personne valide un morceau en attente : on le range."""
    info = load_pending().get(pid)
    if not info:
        notify.send(user, tr(GONE))
        return
    if info.get("predl"):                  # rien de téléchargé : 1er candidat
        pick_pending(user, pid, 0)
        return
    path, meta = Path(info["path"]), info.get("meta") or {}
    if not path.exists():
        drop_pending(pid)
        notify.send(user, tr(GONE))
        return
    label = f"{meta.get('artist') or ''} — {meta.get('title') or ''}"
    try:
        new = filing.store(user, path, meta)
    except Exception as e:                 # le fichier reste en attente
        notify.send(user, tr("❌ Échec du rangement : {why}", why=download.fail_reason(str(e))),
                    buttons(pid, info))
        return
    drop_pending(pid)
    notify.send(user, tr("✅ Validé et rangé : {label}", label=label) if new else tr("📚 Déjà dans Lyrathek : {label}",
                                                                 label=label))


def forget_user(user):
    """Compte supprimé : ses choix en attente partent, ses ajouts restent sans nom."""
    for pid, info in load_pending().items():
        if info.get("user") == user:
            drop_pending(pid)
    history.forget_user(user)


def discard_pending(user, pid):
    if drop_pending(pid):
        notify.send(user, tr("🗑 Abandonné."))
