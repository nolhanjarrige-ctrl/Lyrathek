"""Un morceau de bout en bout : identifier, télécharger, taguer, puis ranger ou demander.

Confiance haute : rangé tout de suite dans la bibliothèque (library.py). Confiance basse : la
personne choisit (pending.py), et rien n'entre sans son accord. Rien d'identifiable : on ne
devine pas, on demande le titre.
"""
import re
import tempfile
from pathlib import Path

from .. import config
from ..i18n import tr
from . import download, filing, identify, notify, owned, pace, pending, same_sound, sources, tags, versions


def correct_pending(user, pid, new_text):
    """La personne a donné le bon titre : on ré-identifie et on range. Renvoie
    False si le morceau n'est plus en attente."""
    info = pending.load_pending().get(pid)
    if not info:
        return False
    s_art, s_tit = sources.split_artist_title(new_text)
    if info.get("sound") and Path(info["sound"]).exists():
        _search_with_hint(user, pid, info["sound"], new_text)
        return True
    if info.get("predl"):
        pace.check(user)
        pending.drop_pending(pid)
        process_track(user, s_art, s_tit)
        return True
    path = Path(info["path"])
    if not path.exists():
        pending.drop_pending(pid)
        return False
    notify.send(user, tr("🔎 Je corrige avec ton titre…"))
    meta = identify.resolve_metadata(s_art, s_tit)
    if not (meta and meta.get("conf", 0) >= config.CONFIDENCE
            and (meta.get("sure") or (s_art and s_tit and identify.similarity(meta.get("title"), s_tit)
                                      >= config.TITLE_FLOOR))):
        # Rien trouvé, ou un sosie : on écrit ce que la personne a dit. Sans artiste, elle
        # ne corrigeait que le titre
        old = info.get("meta") or {}
        meta = {"title": (s_tit or new_text).strip(), "artist": s_art or old.get("artist") or "",
                "album": None, "cover": None, "conf": 100, "videoId": None}
    tags.finalize(path, meta, user)
    pending.set_meta(pid, meta)
    pending.validate_pending(user, pid)            # correction explicite : on fait confiance
    return True


def _search_with_hint(user, pid, sound, words):
    """Un son inconnu et un indice : on compare le son avec ce que l'indice fait trouver."""
    pace.check(user)
    found = versions.Found()
    if config.COMPARE and same_sound.available():
        notify.send(user, tr("🔎 Je compare le son avec les versions de YouTube et SoundCloud…"))
        found = versions.find(sound, versions.from_words(words))
    if found.same:
        notify.send(user, sources.same_msg(found.same))
        process_track(user, found.same["artist"], found.same["title"], trusted={**found.same, "exact": True})
    elif found.close:
        pending.ask_hint(user, pending.keep_sound(sound), found.close)
    else:                                          # rien à comparer : une demande ordinaire
        process_track(user, *sources.split_artist_title(words))
    pending.drop_pending(pid)


def process_track(user, seed_artist, seed_title, download_specs=None,
                  announce=True, trusted=None):
    """Traite UN morceau de bout en bout. Renvoie 'ok' | 'quarantine' | 'owned'.
    Lève une exception en cas d'échec de téléchargement."""
    # Lien direct (YouTube/SC/Bandcamp envoyé par l'utilisateur) vs recherche
    # (texte / extrait). Pour un lien direct, on télécharge CE que l'user a
    # envoyé — la résolution ne sert qu'aux tags.
    is_direct = bool(download_specs)
    exact = bool(trusted and trusted.get("exact"))   # ce son-là (versions.py), et pas un autre

    # 1) identifier + vérifier (pour les tags, et pour un éventuel videoId en
    #    mode recherche)
    if exact:
        meta = {**trusted, "conf": 100, "sure": True}
    else:
        meta = identify.resolve_metadata(seed_artist, seed_title, direct=is_direct, trusted=bool(trusted))

    # Shazam a identifié le morceau mais YouTube Music ne le trouve pas (ou
    # pas sûrement) : on garde les infos Shazam (fiables) et on cherche
    # l'audio sur YouTube / SoundCloud au lieu de proposer des sosies.
    # « Artiste - Titre » tapé à la main et rien de proche sur YT Music : on
    # fait confiance à ce que l'utilisateur a écrit.
    if (not trusted and not is_direct and seed_artist and seed_title
            and (meta is None or meta.get("conf", 0) < 40)):
        trusted = {"artist": seed_artist, "title": seed_title}
    if trusted and not is_direct and not exact:
        # … ET le titre trouvé doit être celui de Shazam : même artiste ne
        # suffit pas (« Bad Boy (Hardtekk) » de KR4XX -> « ARBEITSLOS -
        # Hardtekk » du même KR4XX, puis « déjà dans Lyrathek » à tort)
        ok_meta = (meta is not None and meta.get("conf", 0) >= config.CONFIDENCE
                   and meta.get("sure")
                   and identify.similarity(meta.get("title"), trusted.get("title")) >= config.TITLE_FLOOR)
        if not ok_meta:
            print(f"[shazam] pas trouvé sur YT Music -> recherche YouTube avec "
                  f"les infos Shazam ({trusted.get('artist')} — "
                  f"{trusted.get('title')})", flush=True)
            meta = {"title": trusted.get("title"), "artist": trusted.get("artist"),
                    "album": trusted.get("album"), "cover": trusted.get("cover"),
                    "videoId": None, "conf": max(config.CONFIDENCE, 90), "sure": True}
            meta["candidates"] = [dict(meta)]

    # Lien direct : on ne garde les tags « propres » trouvés par la recherche
    # QUE si l'artiste identifié est bien nommé dans le titre ou la chaîne de la
    # vidéo. Sinon la recherche a trouvé un SOSIE (même titre, autre artiste) :
    # on jette ces tags, on gardera le titre de la vidéo, et quarantaine.
    if is_direct and meta:
        hay = f"{seed_title or ''} {seed_artist or ''}".lower()
        art = (meta.get("artist") or "").lower()
        first_art = re.split(r"\s*(?:,|&|/|feat\.?|ft\.?| x )\s*", art)[0].strip()
        if not first_art or first_art not in hay:
            meta = None
        elif seed_title and identify.similarity(meta.get("title"), seed_title) < config.TITLE_FLOOR:
            meta = None                          # bon artiste, autre morceau : sosie
    # Artiste + titre lus dans la vidéo de la chaîne de l'artiste : fiables.
    if is_direct and meta is None and trusted and trusted.get("direct"):
        meta = {"title": trusted["title"], "artist": trusted["artist"], "album": None,
                "cover": None, "videoId": None, "conf": config.CONFIDENCE, "sure": True}

    if meta:
        tags.clean(meta)

    # 2) sources de téléchargement
    specs = []
    if is_direct:
        specs += list(download_specs)                 # la vidéo envoyée, d'abord
    elif meta and (meta.get("videoId") or meta.get("url")):
        specs.append(meta.get("url") or f"https://music.youtube.com/watch?v={meta['videoId']}")
    label = (f"{meta['artist']} {meta['title']}" if meta
             else f"{seed_artist or ''} {seed_title or ''}").strip()
    if label and not exact:
        specs.append(f"ytsearch1:{label}")
        specs.append(f"scsearch{config.SOUNDCLOUD_TRIES}:{label}")
    if not specs:
        raise RuntimeError(tr("rien à télécharger"))

    # Mode recherche (texte / extrait / Spotify) : si on n'est pas sûr, on
    # demande AVANT de télécharger. (Lien direct : on télécharge ce que
    # l'utilisateur a envoyé, puis quarantaine si besoin, comme avant.)
    if not is_direct and meta is not None:
        pre_t = identify.similarity(meta.get("title"), seed_title or meta.get("title"))
        pre_ok = pre_t >= config.TITLE_FLOOR or bool(meta.get("sure"))
        if not (meta.get("conf", 0) >= config.CONFIDENCE and pre_ok):
            pending.ask_choice(user, meta)
            return "quarantine"

    # Déjà dans la biblio ? (identification fiable seulement)
    if meta is not None:
        own = owned.already_owned(meta.get("artist"), meta.get("title"))
        if own:
            if announce:
                notify.send(user, f"📚 {owned.owned_word(own)} : {own.get('artist')} — "
                              f"{own.get('title')}")
            return "owned"

    pace.take(user)
    if announce:
        notify.send(user, tr("⬇️ Téléchargement de « {label} »…", label=label))

    with tempfile.TemporaryDirectory(dir=config.TMP_DIR) as tmp:
        mp3 = download.download_audio(specs, tmp)

        # 3) métadonnées finales : la résolution si on en a une, sinon l'amorce
        if meta:
            final = dict(meta)
        else:
            final = tags.clean({"title": seed_title or label, "artist": seed_artist or "",
                                "album": None, "cover": None, "conf": 0})

        # 4) confiance -> routage
        conf = final.get("conf", 0)
        tsim = identify.similarity(final.get("title"), seed_title or final.get("title"))
        # smart_search a déjà croisé titre + artiste : la requête contient aussi
        # l'artiste, donc tsim (titre seul vs requête entière) serait trop bas.
        title_ok = tsim >= config.TITLE_FLOOR or bool(final.get("sure"))
        high = (meta is not None and conf >= config.CONFIDENCE and title_ok)

        tags.finalize(mp3, final, user)
        label = f"{final.get('artist') or ''} — {final.get('title') or ''}"
        if not high:                       # pas sûr : la personne tranche
            pending.quarantine(user, mp3, final)
            return "quarantine"
        if not filing.store(user, mp3, final):
            if announce:
                notify.send(user, tr("📚 Déjà dans Lyrathek : {label}", label=label))
            return "owned"
        if announce:
            notify.send(user, tr("✅ Ajouté : {label}\n🔗 {link}\nIl arrive dans l'application d'ici "
                                 "quelques minutes.",
                                 label=label, link=identify.yt_link(final)))
        return "ok"
