"""Écrire les tags, la pochette et l'origine dans un fichier."""
import re
from pathlib import Path

from ..i18n import tr
from . import cover_art, identify, title_tidy
from .ytmusic import ytm


def write_tags(path, title, artist, album):
    from mutagen import File as MutagenFile
    audio = MutagenFile(str(path), easy=True)
    if audio is None:
        return
    if audio.tags is None:
        try:
            audio.add_tags()
        except Exception:
            pass
    if title:
        audio["title"] = title
    if artist:
        audio["artist"] = artist
    if album:
        audio["album"] = album
    audio.save()


def embed_cover(path, url=None, data=None):
    """Intègre une pochette (octets JPEG `data`, ou téléchargée depuis `url`)."""
    if data is None:
        # Téléchargement seulement via cover_art.fetch (https + domaines
        # autorisés) : l'URL peut venir d'un utilisateur du site.
        if not url:
            return
        try:
            data = cover_art.fetch(url)
        except Exception:
            return
    try:
        from mutagen.mp3 import MP3
        from mutagen.id3 import ID3, APIC
        a = MP3(str(path), ID3=ID3)
        try:
            a.add_tags()
        except Exception:
            pass
        a.tags.delall("APIC")
        a.tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover",
                        data=data))
        a.save()
    except Exception:
        pass


def has_cover(path):
    try:
        from mutagen.id3 import ID3
        return bool(ID3(str(path)).getall("APIC"))
    except Exception:
        return False


def set_comment(path, text):
    try:
        from mutagen.id3 import ID3, COMM
        try:
            tags = ID3(str(path))
        except Exception:
            tags = ID3()
        tags.delall("COMM")
        tags.add(COMM(encoding=3, lang="fra", desc="", text=text))
        tags.save(str(path))
    except Exception as e:
        print(f"[lyra] commentaire non écrit : {e}", flush=True)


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


def finalize(path, meta, user):
    """Écrit les tags, la pochette et l'origine dans le fichier. Sans album connu,
    album = titre (convention des singles)."""
    if meta.get("artist"):                        # « Chaîne, Vrai artiste » -> vrai artiste
        meta["artist"] = title_tidy.clean_artist(meta["artist"])
    album = (meta.get("album") or "").strip() or (meta.get("title") or "").strip()
    write_tags(path, meta.get("title"), meta.get("artist"), album or None)
    try:
        data, src = find_cover(path, meta)
    except Exception as e:
        print(f"[lyra] pochette : {e}", flush=True)
        data, src = None, None
    if data:
        embed_cover(path, data=data)
        print(f"[lyra] pochette : {src}", flush=True)
    set_comment(path, tr("Ajouté avec Lyrathek par {user}", user=user))
