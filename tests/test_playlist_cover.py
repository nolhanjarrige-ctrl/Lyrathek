"""Les pochettes de playlists : dessinées, et sans carrés à la place des lettres."""
import io

import pytest
from PIL import Image

from lyra.music import playlist_cover

ART = [Image.new("RGB", (300, 300), c) for c in ((200, 30, 30), (20, 30, 200))]


@pytest.mark.parametrize("title, drawn", [
    ("Été à Lyon 🎵", "Été à Lyon"), ("🎵🎵", "Playlist"), ("Rock & roll — 2026", "Rock & roll — 2026"),
    ("E\u0301te\u0301", "Été"), ("桜 の歌", ""), ("Мой плейлист", ""), ("أغاني", ""), ("Việt Nam", "")])
def test_titre_dessinable(title, drawn):
    assert playlist_cover.clean_title(title) == drawn


@pytest.mark.filterwarnings("error")
def test_dessine_dans_tous_les_cas():
    images = {playlist_cover.render_mix(ART[:n], title, badge=b)
              for n in (0, 1, 2) for title, b in (("Été", None), ("桜", 3))}
    assert len(images) == 6
    assert all(Image.open(io.BytesIO(x)).size == (600, 600) for x in images)
