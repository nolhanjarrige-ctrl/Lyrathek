"""Les liens : ce qu'on refuse, et ce qu'on en lit."""
import json
import socket
import stat

import pytest

from lyra import config
from lyra.jobs import requests, store, work
from lyra.music import clips, deezer, playlist_sources, sources, spotify, webpage


@pytest.fixture
def ytdlp(tmp_path, monkeypatch):
    """ytdlp(données) : un faux yt-dlp qui répond ces données."""
    monkeypatch.setattr(webpage, "check_public", lambda url: None)

    def answer(data):
        fake = tmp_path / "yt-dlp"
        fake.write_text(f"#!/bin/sh\necho \"$@\" > {tmp_path}/args\ncat <<'FIN'\n{json.dumps(data)}\nFIN\n")
        fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
        monkeypatch.setattr(config, "YTDLP", str(fake))
        return tmp_path / "args"
    return answer


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:4533/x.mp3", "http://localhost/x", "http://10.0.0.1/", "http://169.254.169.254/latest",
    "http://100.64.0.1/", "http://[::1]/", "http://[::ffff:127.0.0.1]/", "http://2130706433/", "http://moi@127.0.0.1/",
    "http://[mal/", "http:///x"])
def test_refuse_le_reseau_du_serveur(url):
    with pytest.raises(RuntimeError, match="site public"):
        sources.seed_from_spec(url, print)


def test_refuse_un_nom_qui_mene_au_reseau_local(monkeypatch):
    where = {"mixte.exemple": ["8.8.8.8", "10.0.0.1"], "public.exemple": ["8.8.8.8", "2001:4860:4860::8888"]}
    monkeypatch.setattr(socket, "getaddrinfo", lambda h, *_a: [(0, 0, 0, "", (ip, 0)) for ip in where[h]])
    webpage.check_public("https://public.exemple/x")
    with pytest.raises(RuntimeError):
        webpage.check_public("https://mixte.exemple/x")


def test_un_album_n_est_pas_un_morceau(ytdlp):
    ytdlp({"_type": "playlist", "title": "Mon album", "entries": [{"title": "Piste 1"}, {"title": "Piste 2"}]})
    with pytest.raises(RuntimeError, match="plusieurs morceaux"):
        sources.media_meta("https://x.bandcamp.com/album/y")


def test_une_video_dans_sa_playlist(ytdlp):
    args = ytdlp({"title": "Titan", "uploader": "NOMAD"})
    assert sources.media_meta("https://www.youtube.com/watch?v=abcdefghijk&list=PL1") == ("Titan", "NOMAD")
    assert "--no-playlist" in args.read_text()
    ytdlp({"_type": "playlist", "title": "Publication", "entries": [{"title": "Titan", "uploader": "NOMAD"}]})
    assert sources.media_meta("https://exemple.org/p/1") == ("Titan", "NOMAD")


@pytest.mark.parametrize("url", ["https://www.dropbox.com/s/x.mp3", "https://www.netflix.com/x"])
def test_ces_sites_ne_sont_pas_des_extraits(ytdlp, url):
    ytdlp({"title": "NOMAD - Titan"})
    assert sources.seed_from_spec(url, print) == ("NOMAD", "Titan", [url], False, None)


def test_un_morceau_deezer(ytdlp, monkeypatch):
    monkeypatch.setattr(webpage, "get", None)
    monkeypatch.setattr(deezer.track, "__defaults__", (lambda url, **_k: json.dumps(
        {"title": "Titan", "artist": {"name": "NOMAD"}, "album": {"title": "EP", "cover_xl": "c"}}),))
    for url in ("https://www.deezer.com/fr/track/42", "https://deezer.com/track/42?utm=x"):
        artist, title, specs, _clip, hit = sources.seed_from_spec(url, print)
        assert (artist, title, specs, hit["album"]) == ("NOMAD", "Titan", None, "EP")
    with pytest.raises(RuntimeError, match="introuvable"):
        deezer.track(1, get=lambda *a, **k: '{"error": {"code": 800}}')


def test_lien_court_vers_un_morceau_spotify(monkeypatch):
    monkeypatch.setattr(clips, "resolve_url", lambda url: "https://open.spotify.com/track/4uLU6hMCjMI75M1A2tKUQC?si=x")
    monkeypatch.setattr(work.WORK, "short", [])
    store.FEED.data.clear()
    requests.job_text("lea", "écoute https://spotify.link/abc !")
    assert [(j[1].__name__, j[2]) for j in work.WORK.short] == [("handle_spotify", ("track", "4uLU6hMCjMI75M1A2tKUQC"))]


@pytest.mark.parametrize("link", ["open.spotify.com/intl-pt-BR/track/4uLU6", "open.spotify.com/embed/track/4uLU6",
                                  "spotify:track:4uLU6"])
def test_formes_d_un_lien_spotify(link):
    assert spotify.SPOTIFY_RE.search(link).groups() == ("track", "4uLU6")


def test_playlist_apple_lit_la_bonne_adresse():
    info = playlist_sources.detect("http://10.0.0.1/ https://music.apple.com/fr/playlist/ete/pl.u-1?x=1")
    assert info["url"] == "https://music.apple.com/fr/playlist/ete/pl.u-1" and info["id"] == "pl.u-1"
