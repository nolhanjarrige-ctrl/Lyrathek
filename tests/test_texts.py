import json
import re

import texts

from lyra import i18n


def places(text):
    return sorted(set(re.findall(r"\{\w+\}", text)))


def tags(text):
    return sorted(re.findall(r"</?\w+", text))


def test_tout_est_traduit():
    want = texts.all_texts()
    have = json.loads((texts.LYRA / "locales" / "en.json").read_text(encoding="utf-8"))
    assert not set(want) - set(have), "sans traduction"
    assert not set(have) - set(want), "traduction inutile"
    for fr, en in have.items():
        assert places(fr) == places(en) and tags(fr) == tags(en), fr
        assert fr[:1].isspace() == en[:1].isspace() or fr.startswith(" ;"), fr


def test_langue_de_chacun():
    with i18n.speaking("en"):
        assert i18n.tr("il y a {m} min", m=3) == "3 min ago"
        page = i18n.page('<html lang="{{LANG}}">[[Se\n connecter]]<script>{{TEXTS}} [[1, 2]]')
        assert page.startswith('<html lang="en">Sign in<script>{') and page.endswith("[[1, 2]]")
    assert i18n.tr("il y a {m} min", m=3) == "il y a 3 min"
    assert i18n.from_header("de-DE,en-US;q=0.8,fr;q=0.5") == "en" and i18n.from_header("de") is None


def test_pages_sans_emoji():
    """L'interface n'a que ses icônes ; les émojis ne servent qu'à lire les messages du serveur."""
    for page in ("web.html", "setup.html"):
        for line in (texts.LYRA / page).read_text(encoding="utf-8").splitlines():
            if re.search("[\u2600-\u27bf\u2b00-\u2bff\U0001f000-\U0001faff]", line):
                assert re.match(r'const (MARKS|plain) =|  "', line), line


def test_icones_presentes():
    page = (texts.LYRA / "web.html").read_text(encoding="utf-8")
    have = set(re.findall(r'<symbol id="i-(\w+)"', page))
    used = set(re.findall(r'href="#i-(\w+)"', page)) | set(re.findall(r'\bic\("(\w+)"', page))
    assert used <= have, used - have


def test_emojis_du_serveur_connus():
    """Tout émoji écrit par le serveur est changé en icône, ou retiré, par la page."""
    page = (texts.LYRA / "web.html").read_text(encoding="utf-8")
    marks = page[page.index("const MARKS"):page.index("const markRe")]
    for path in texts.LYRA.rglob("*.py"):
        for text in texts.in_python(path):
            for c in re.findall("[\u2600-\u27bf\u2b00-\u2bff\U0001f000-\U0001faff]", text):
                assert c in marks, (path.name, c, text)
