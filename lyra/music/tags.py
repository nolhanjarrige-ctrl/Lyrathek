"""Écrire les tags, la pochette et l'origine dans un fichier : MP3, M4A, FLAC, OGG, OPUS."""
import base64
import re
from pathlib import Path

from mutagen import File as MutagenFile
from mutagen.easyid3 import EasyID3
from mutagen.easymp4 import EasyMP4Tags
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, COMM
from mutagen.mp4 import MP4, MP4Cover

from ..i18n import tr
from . import cover_art, details, identify, title_tidy
from .ytmusic import ytm

# Plusieurs artistes : ARTIST garde le texte affiché, ARTISTS les noms un par un (lu par Navidrome)
EasyID3.RegisterTXXXKey("artists", "ARTISTS")
EasyMP4Tags.RegisterFreeformKey("artists", "ARTISTS")
EasyMP4Tags.RegisterFreeformKey("isrc", "ISRC")


def _open(path, easy=False):
    audio = MutagenFile(str(path), easy=easy)
    if audio is None:
        raise RuntimeError(f"fichier audio illisible : {Path(path).name}")
    if audio.tags is None:
        audio.add_tags()
    return audio


def read(path):
    """Les tags du fichier, sous les mêmes noms dans tous les formats : {nom: [valeurs]}."""
    audio = MutagenFile(str(path), easy=True)
    if audio is None:
        raise RuntimeError(f"fichier audio illisible : {Path(path).name}")
    return {k.lower(): [str(v) for v in audio[k]] for k in (audio.keys() if audio.tags else ())}


def put_back(path, old):
    """Remet d'anciennes valeurs ; un tag qui n'existait pas est retiré."""
    audio = _open(path, easy=True)
    for k, v in old.items():
        if v:
            audio[k] = v
        elif k in audio:
            del audio[k]
    audio.save()


def write_tags(path, title=None, artist=None, album=None, **more):
    """Écrit ces tags et laisse les autres. Relit le fichier : des tags qui n'ont pas tenu
    (en-tête abîmé) sont refaits de zéro, sinon c'est une erreur, jamais un morceau sans nom."""
    want = {k: v if isinstance(v, list) else [v]
            for k, v in {"title": title, "artist": artist, "album": album, **more}.items() if v}

    def write():
        audio = _open(path, easy=True)
        for k, v in want.items():
            audio[k] = v
        audio.save()
        got = MutagenFile(str(path), easy=True)
        return all(list(got.get(k) or []) == v for k, v in want.items())
    if not want or write():
        return
    MutagenFile(str(path)).delete()
    if not write():
        raise RuntimeError(f"tags non écrits : {Path(path).name}")


def _picture(data):
    pic = Picture()
    pic.type, pic.mime, pic.desc, pic.data = 3, "image/jpeg", "Cover", data
    return pic


def embed_cover(path, data):
    """Intègre une pochette (octets JPEG) à la place de l'ancienne."""
    audio = _open(path)
    if isinstance(audio, MP4):
        audio["covr"] = [MP4Cover(data, MP4Cover.FORMAT_JPEG)]
    elif isinstance(audio, FLAC):
        audio.clear_pictures()
        audio.add_picture(_picture(data))
    elif hasattr(audio.tags, "delall"):
        audio.tags.delall("APIC")
        audio.tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=data))
    else:
        audio["metadata_block_picture"] = [base64.b64encode(_picture(data).write()).decode()]
    audio.save()


def drop_cover(path):
    audio = _open(path)
    if isinstance(audio, FLAC):
        audio.clear_pictures()
    elif hasattr(audio.tags, "delall"):
        audio.tags.delall("APIC")
    else:
        for k in ("covr", "metadata_block_picture"):
            if k in audio:
                del audio[k]
    audio.save()


def has_cover(path):
    try:
        audio = MutagenFile(str(path))
        if hasattr(audio.tags, "getall"):
            return bool(audio.tags.getall("APIC"))
        return bool(getattr(audio, "pictures", None) or audio.get("covr") or audio.get("metadata_block_picture"))
    except Exception:
        return False


def set_comment(path, text):
    audio = _open(path)
    if isinstance(audio, MP4):
        audio["\xa9cmt"] = [text]
    elif hasattr(audio.tags, "delall"):
        audio.tags.delall("COMM")
        audio.tags.add(COMM(encoding=3, lang="fra", desc="", text=text))
    else:
        audio["comment"] = [text]
    audio.save()


def find_cover(path, meta):
    """VRAIE pochette (carrée, ≥ 500 px) -> (jpeg, source) ou (None, None).
    Ordre (cover_art.best_cover) : pochette de l'identification, iTunes puis
    Deezer (vérifiés), album YouTube Music de la vidéo, miniature YT Music
    agrandie, image HD de la vidéo recadrée ; la miniature 480×360 n'est plus
    qu'un dernier recours."""
    artist, title = meta.get("artist"), meta.get("title")
    m = re.match(r"dl_([A-Za-z0-9_-]{11})$", Path(path).stem)
    vid = meta.get("videoId") or (m.group(1) if m else None)

    def _look(fn):
        def run():
            r = fn(artist, title) if artist and title else None
            return r.get("cover") if r else None
        return run

    return cover_art.best_cover(meta.get("cover"),
                                (_look(identify.itunes_lookup), _look(identify.deezer_lookup)),
                                vid=vid, ytm=ytm())


def add_cover(path, meta):
    """Cherche la pochette et l'intègre. Faux s'il n'y en a pas."""
    try:
        data, src = find_cover(path, meta)
        if data:
            embed_cover(path, data)
            print(f"[lyra] pochette : {src}", flush=True)
        return bool(data)
    except Exception as e:
        print(f"[lyra] pochette : {e}", flush=True)
        return False


def clean(meta):
    """Des noms propres : « Chaîne, Vrai artiste » -> vrai artiste, « Titan (Official Video) » -> Titan."""
    if meta.get("artist"):
        meta["artist"] = title_tidy.clean_artist(meta["artist"])
    if meta.get("title"):
        meta["title"] = title_tidy.clean_title(meta["title"], meta.get("artist"))
    return meta


def finalize(path, meta, user):
    """Nettoie `meta`, puis écrit dans le fichier les tags, la pochette et l'origine. Sans album
    connu, album = titre (convention des singles)."""
    more = details.look(clean(meta))
    album = (more.pop("album", None) or meta.get("album") or "").strip() or (meta.get("title") or "").strip()
    if more.get("tracknumber"):
        meta["album"] = album                     # rangé dans le dossier de cet album
    meta["albumartist"] = more.get("albumartist") or ""
    write_tags(path, meta.get("title"), meta.get("artist"), album, **more)
    add_cover(path, meta)
    set_comment(path, tr("Ajouté avec Lyrathek par {user}", user=user))


def complete(path, meta):
    """Un fichier envoyé par la personne : ses tags restent, on n'ajoute que ce qui manque."""
    have = MutagenFile(str(path), easy=True) or {}
    more = {**details.look(meta), "title": meta["title"], "artist": meta["artist"]}
    more["album"] = meta.get("album") or more.get("album") or meta["title"]
    if len(have.get("artist") or []) > 1:
        more["artists"] = list(have["artist"])
    write_tags(path, **{k: v for k, v in more.items() if not have.get(k)})
    if not has_cover(path):
        add_cover(path, meta)
