"""Les travaux d'une demande : texte ou lien, son à reconnaître, fichier envoyé, réponse à un choix."""
import re
from pathlib import Path

from mutagen import File as MutagenFile, MutagenError

from .. import config
from ..i18n import tr
from ..music import (clips, download, filing, history, owned, pace, pending, pipeline, playlist_sources, shazam_id,
                     sources, spotify, tags, versions)
from . import artists, batches, channels, playlists_follow
from .store import FEED
from .work import enqueue, enqueue_lot, file_job, job


@job
def job_text(user, text, no_artist=False):
    ch = channels.CHANNEL_RE.search(text)
    if ch and channels.offer_channel(user, ch.group(1)):
        return
    text = playlist_sources.expand(text, clips.resolve_url)
    info = playlist_sources.detect(text)
    if info:
        pace.allowed()
        enqueue_lot(user, playlists_follow.job_playlist_import, info)
        return
    m = spotify.SPOTIFY_RE.search(text)
    if m:
        pace.allowed()
        (enqueue if m[1] == "track" else enqueue_lot)(user, batches.handle_spotify, m[1], m[2])
        return
    if not no_artist and artists.offer_artist(user, text):
        return
    try:
        seed_artist, seed_title, specs, _clip, trusted = sources.seed_from_spec(
            text, lambda t: FEED.add(user, t))
        pipeline.process_track(user, seed_artist, seed_title,
                               download_specs=specs, trusted=trusted)
    except sources.ShortMusicUnknown as e:
        if e.sound:
            pending.ask_hint(user, e.sound, e.close)
            return
        FEED.add(user, tr("⚠️ Je n'ai pas réussi à identifier la musique de ce clip. Si tu "
                          "connais son titre (souvent dans la légende), écris-le et je le "
                          "récupère."))


@file_job
def job_listen(user, path):
    try:
        if not shazam_id.available():
            FEED.add(user, tr("🎧 Reconnaissance audio pas installée sur le serveur."))
            return
        FEED.add(user, tr("🎧 J'écoute…"))
        hit = None
        try:
            hit = shazam_id.recognize_file(path)
        except Exception as e:
            print(f"[web] shazam : {e}", flush=True)
        sure = bool(hit and hit.get("sure") is not False)
        if hit and config.COMPARE and config.DOWNLOADS and (not sure or hit.get("speed")):
            FEED.add(user, tr("🔎 Je compare le son avec les versions de YouTube et SoundCloud…"))
            found = versions.find(path, versions.around(hit["artist"], hit["title"], hit.get("speed")))
            if found.same:
                FEED.add(user, sources.same_msg(found.same))
                enqueue(user, job_heard, {**found.same, "exact": True})
                return
        if sure:
            FEED.add(user, sources.heard_msg(hit))
            enqueue(user, job_heard, hit)
            return
        if hit:
            FEED.add(user, shazam_id.unsure_msg(hit))
        sound = pending.keep_sound(path)
        if sound:
            pending.ask_hint(user, sound)
        elif not hit:
            FEED.add(user, tr("🤷 Pas reconnu. Essaie un passage plus long ou moins bruité "
                              "(le refrain, sans parler par-dessus), ou tape le titre."))
    finally:
        Path(path).unlink(missing_ok=True)


@job
def job_heard(user, hit):
    pipeline.process_track(user, hit["artist"] or None, hit["title"], trusted=hit)


@file_job
def job_add_file(user, path, name):
    """Range un morceau envoyé par la personne : ses propres tags d'abord, sinon
    un nom de fichier « Artiste - Titre », sinon l'écoute (Shazam)."""
    path = Path(path)
    try:
        try:
            audio = MutagenFile(str(path), easy=True)
        except MutagenError:
            audio = None
        if audio is None:
            FEED.add(user, tr("⚠️ « {name} » n'est pas un fichier de musique lisible.", name=name))
            return
        found = audio.tags or {}
        meta = {k: str((found.get(k) or [""])[0]).strip() for k in ("artist", "title", "album")}
        kept = dict(meta)
        if not (meta["artist"] and meta["title"]):
            stem = re.sub(r"^\d{1,3}(?:\s*[.)\-_]\s*|\s+)(?=\D)", "", Path(name).stem)
            artist, title = sources.split_artist_title(stem.replace("_", " "))
            meta["artist"], meta["title"] = meta["artist"] or artist or "", meta["title"] or title or ""
        if not meta["artist"] and shazam_id.available():
            try:
                hit = shazam_id.recognize_file(str(path))
            except Exception as e:
                print(f"[web] shazam : {e}", flush=True)
                hit = None
            if hit and hit.get("sure") is not False:
                meta.update(artist=hit["artist"], title=hit["title"], album=hit.get("album") or "")
        if not (meta["artist"] and meta["title"]):
            FEED.add(user, tr("⚠️ Je ne sais pas de qui est « {name} ». Renomme le fichier "
                              "« Artiste - Titre » et renvoie-le.", name=name))
            return
        own = owned.already_owned(meta["artist"], meta["title"])
        label = f"{meta['artist']} — {meta['title']}"
        if own:
            FEED.add(user, tr("📚 Déjà dans Lyrathek : {label}", label=label))
            return
        # Seulement ce qui manque : récrire « Daft Punk + Pharrell » n'en garderait que le premier
        new = {k: v for k, v in {**meta, "album": meta["album"] or meta["title"]}.items() if v != kept[k]}
        tags.write_tags(path, new.get("title"), new.get("artist"), new.get("album"))
        if path.suffix == ".mp3" and not tags.has_cover(path):
            data, _src = tags.find_cover(path, meta)
            if data:
                tags.embed_cover(path, data)
        new = filing.store(user, path, meta)
        FEED.add(user, tr("✅ Ajouté : {label}", label=label) if new
                 else tr("📚 Déjà dans Lyrathek : {label}", label=label))
    finally:
        path.unlink(missing_ok=True)


@job
def job_action(user, data, mid, label):
    FEED.mark_used(user, mid, label)
    if data.startswith("ok:"):
        pending.validate_pending(user, data[3:])
    elif data.startswith("no:"):
        pending.discard_pending(user, data[3:])
    elif data.startswith("pk:"):
        _, pid, idx = data.split(":", 2)
        pending.pick_pending(user, pid, int(idx))
    elif data.startswith("all:"):
        enqueue_lot(user, batches.job_take_all, data[4:])


@job
def job_correct(user, pid, text, mid):
    FEED.mark_used(user, mid, f"✏️ {text}")
    if not pipeline.correct_pending(user, pid, text):
        FEED.add(user, tr("⚠️ Ce morceau n'est plus en attente."))


@job
def job_undo(user, rid):
    FEED.add(user, history.do_undo(rid)[1])


@job
def job_pick(user, c):
    """Morceau choisi dans les propositions : on prend CE morceau-là."""
    try:
        own = owned.already_owned(c.get("artist"), c.get("title"))
        if own:
            FEED.add(user, f"📚 {owned.owned_word(own)} : {own.get('artist')} — {own.get('title')}")
            return
        pace.check(user)
        FEED.add(user, tr("⬇️ Téléchargement de « {artist} — {title} »…",
                          artist=c.get('artist'), title=c.get('title')))
        if filing.fetch_candidate(user, c):
            FEED.add(user, tr("✅ Ajouté : {artist} — {title}\nIl arrive dans l'application "
                              "d'ici quelques minutes.",
                              artist=c.get('artist'), title=c.get('title')))
        else:
            FEED.add(user, tr("📚 Déjà dans Lyrathek : {artist} — {title}",
                              artist=c.get('artist'), title=c.get('title')))
    except pace.Refused:
        raise
    except Exception as e:
        FEED.add(user, f"❌ {c.get('title')} : {download.fail_reason(str(e))}")
