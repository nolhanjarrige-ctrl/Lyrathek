"""Les morceaux en attente (pending.json) : pas sûr, la personne choisit, valide ou jette."""
import json
import secrets
import shutil
import time
from pathlib import Path

from .. import config
from ..i18n import mark, tr
from . import download, filing, history, identify, notify, owned, pace

PENDING_DIR = config.DATA_DIR / "pending"
PENDING_FILE = config.DATA_DIR / "pending.json"


def load_pending():
    try:
        return json.loads(PENDING_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_pending(d):
    try:
        PENDING_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = PENDING_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(PENDING_FILE)
    except Exception as e:
        print(f"[lyra] pending non sauvé : {e}", flush=True)


def purge_pending():
    """Supprime les quarantaines trop vieilles (fichier + entrée)."""
    d = load_pending()
    now = time.time()
    changed = False
    for pid, info in list(d.items()):
        if now - info.get("ts", now) > config.PENDING_DAYS * 86400:
            try:
                if info.get("path"):
                    Path(info["path"]).unlink(missing_ok=True)
            except Exception:
                pass
            d.pop(pid, None)
            changed = True
    if changed:
        save_pending(d)


_DIGITS = ["1️⃣", "2️⃣", "3️⃣"]


def quarantine(user, mp3, meta):
    """Déplace le mp3 en quarantaine locale et envoie la demande de validation,
    avec le LIEN du morceau choisi + une courte liste d'alternatives cliquables.
    Rien n'entre dans la biblio tant que l'utilisateur n'a pas tranché."""
    PENDING_DIR.mkdir(parents=True, exist_ok=True)
    pid = secrets.token_hex(4)
    dest = PENDING_DIR / f"{pid}.mp3"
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
    buttons = [{"text": tr("✅ Valider"), "data": f"ok:{pid}"},
               {"text": tr("🗑 Jeter"), "data": f"no:{pid}"}]
    buttons += [{"text": _DIGITS[i], "data": f"pk:{pid}:{i + 1}"} for i in range(len(alts))]

    d = load_pending()
    d[pid] = {"path": str(dest), "user": user, "meta": filing.flat(meta),
              "candidates": [filing.flat(c) for c in cands], "ts": time.time()}
    save_pending(d)
    notify.send(user, "\n".join(lines), buttons)


def ask_choice(user, meta):
    """Pas sûr ET rien de téléchargé : on propose les candidats en boutons et on
    ne télécharge QUE celui que l'utilisateur choisit (pas de double
    téléchargement, pas de fichier orphelin en quarantaine)."""
    cands = meta.get("candidates") or [meta]
    pid = secrets.token_hex(4)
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
    buttons = [{"text": _DIGITS[i], "data": f"pk:{pid}:{i}"} for i in range(len(cands[:3]))]
    buttons.append({"text": tr("🗑 Aucun"), "data": f"no:{pid}"})
    d = load_pending()
    d[pid] = {"path": None, "predl": True, "user": user, "meta": filing.flat(meta),
              "candidates": [filing.flat(c) for c in cands[:3]], "ts": time.time()}
    save_pending(d)
    notify.send(user, "\n".join(lines), buttons)


def drop_pending(pid):
    """Oublie une demande en attente et efface son fichier. Renvoie sa fiche."""
    d = load_pending()
    info = d.pop(pid, None)
    save_pending(d)
    if info and info.get("path"):
        Path(info["path"]).unlink(missing_ok=True)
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
        notify.send(user, tr("❌ Échec : {why}", why=download.fail_reason(str(e))))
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
        notify.send(user, tr("❌ Échec du rangement : {why}", why=download.fail_reason(str(e))))
        return
    drop_pending(pid)
    notify.send(user, tr("✅ Validé et rangé : {label}", label=label) if new else tr("📚 Déjà dans Lyrathek : {label}",
                                                                 label=label))


def forget_user(user):
    """Compte supprimé : ses choix en attente partent, ses ajouts restent sans nom."""
    for pid, info in list(load_pending().items()):
        if info.get("user") == user:
            drop_pending(pid)
    added = history.load_added()
    for e in added:
        if e.get("user") == user:
            e["user"] = None
    history.save_added(added)


def discard_pending(user, pid):
    if drop_pending(pid):
        notify.send(user, tr("🗑 Abandonné."))
