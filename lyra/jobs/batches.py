"""Plusieurs morceaux d'un coup : liens Spotify, listes cochées, « Tout prendre »."""
import time

from .. import config
from ..i18n import tr
from ..music import download, filing, owned, pace, pending, pipeline, spotify
from .store import FEED
from .work import job


@job
def handle_spotify(user, kind, sid):
    try:
        label, tracks = spotify.resolve(kind, sid)
    except Exception as e:
        FEED.add(user, tr("❌ Spotify : {why}", why=str(e)[:200]))
        return
    if not tracks:
        FEED.add(user, tr("❌ Spotify : aucun titre trouvé."))
        return
    total = len(tracks)
    if total > config.SPOTIFY_MAX:
        FEED.add(user, tr("🎧 {label} — {total} titres, je prends les {spotify_max} premiers "
                          "(plafond).",
                          label=label, total=total, spotify_max=config.SPOTIFY_MAX))
        tracks = tracks[:config.SPOTIFY_MAX]
    else:
        FEED.add(user, tr("🎧 {label} — {total} titre(s). Traitement…", label=label, total=total))

    ok = quarantined = owned = 0
    fails = []
    t0 = time.time()
    for i, (artist, title) in enumerate(tracks, 1):
        pace.between()
        try:
            status = pipeline.process_track(user, artist, title, announce=False)
            if status == "ok":
                ok += 1
            elif status == "quarantine":
                quarantined += 1
            elif status == "owned":
                owned += 1
        except pace.Refused:
            raise
        except Exception as e:
            fails.append((artist, title, download.fail_reason(str(e))))
            print(f"[spotify] échec « {artist} - {title} » : {e}", flush=True)
        if len(tracks) > 1 and (i % 10 == 0 or i == len(tracks)):
            FEED.add(user, tr("… {i}/{n}  ·  ✅ {ok}  ·  📚 {owned}  ·  ⚠️ {quarantined} à "
                              "valider  ·  ❌ {n2}",
                              i=i, n=len(tracks), ok=ok, owned=owned, quarantined=quarantined, n2=len(fails)))

    mins, secs = divmod(int(time.time() - t0), 60)
    lines = [tr("✅ {label} : {ok} rangé(s), {owned} déjà dans Lyrathek, {quarantined} en "
                "attente de validation  (en {mins}m{secs}).",
                label=label, ok=ok, owned=owned, quarantined=quarantined, mins=mins, secs=f"{secs:02d}")]
    if fails:
        lines.append("")
        lines.append(tr("❌ {n} échec(s) :", n=len(fails)))
        for artist, title, reason in fails[:15]:
            who = f"{artist} – {title}" if artist else title
            lines.append(f"• {who} — {reason}")
        if len(fails) > 15:
            lines.append(tr("… + {more} autre(s)", more=len(fails) - 15))
    FEED.add(user, "\n".join(lines))


def take_many(user, tracks, label, again=None):
    """Télécharge une liste de candidats, avec progression et bilan. `again(ratés)` donne
    les boutons du bilan pour réessayer."""
    ok, already, fails = 0, 0, []
    total = len(tracks)
    t0 = time.time()
    for i, (c, local) in enumerate(tracks, 1):
        pace.between()
        try:
            if owned.already_owned(c.get("artist"), c.get("title")):
                already += 1
            elif filing.fetch_candidate(user, c, local):
                ok += 1
            else:
                already += 1
        except pace.Refused:
            raise
        except Exception as e:
            fails.append((c, download.fail_reason(str(e))))
            print(f"[web] échec « {c.get('artist')} - {c.get('title')} » : {e}",
                  flush=True)
        if total > 3 and (i % 5 == 0) and i < total:
            FEED.add(user, f"… {i}/{total}  ·  ✅ {ok}  ·  📚 {already}  ·  "
                           f"❌ {len(fails)}")
    mins, secs = divmod(int(time.time() - t0), 60)
    lines = [tr("✅ {label} : {ok} ajouté(s), {owned} déjà dans Lyrathek, {n} échec(s) (en "
                "{mins} min {secs} s).",
                label=label, ok=ok, owned=already, n=len(fails), mins=mins, secs=f"{secs:02d}")]
    for c, why in fails[:10]:
        lines.append(f"• {c.get('title')} — {why}")
    if ok:
        lines.append(tr("Ils arrivent dans l'application d'ici quelques minutes."))
    FEED.add(user, "\n".join(lines), again([c for c, _ in fails]) if again and fails else None)
    return not fails


@job
def job_take_all(user, pid):
    """« Tout prendre » sur un choix : toutes les propositions."""
    info = pending.load_pending().get(pid)
    if not info:
        FEED.add(user, tr("⚠️ Ce choix n'est plus en attente."))
        return
    cands = info.get("candidates") or []
    local = info.get("path") if not info.get("predl") else None
    FEED.add(user, tr("⬇️ Je prends les {n} versions…", n=len(cands)))
    if take_many(user, [(c, local if k == 0 else None) for k, c in enumerate(cands)],
                 tr("Toutes les versions"), again=lambda failed: pending.keep_failed(pid, failed)):
        pending.drop_pending(pid)
