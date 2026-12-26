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
        assert fr[:1].isspace() == en[:1].isspace() or fr.startswith((" ;", " :")), fr


def test_langue_de_chacun():
    with i18n.speaking("en"):
        assert i18n.tr("il y a {m} min", m=3) == "3 min ago"
        page = i18n.page('<html lang="{{LANG}}">[[Se\n connecter]]<script>{{TEXTS}} [[1, 2]]')
        assert page.startswith('<html lang="en">Sign in<script>{') and page.endswith("[[1, 2]]")
    assert i18n.tr("il y a {m} min", m=3) == "il y a 3 min"
    assert i18n.from_header("de-DE,en-US;q=0.8,fr;q=0.5") == "en" and i18n.from_header("de") is None


def test_ponctuation_insecable():
    """Ni « : » ni « » » seuls en début de ligne, en français seulement ; les clés n'en savent rien."""
    with i18n.speaking("fr"):
        assert i18n.page("[[Autre choix : Symfonium]] <a> : b") == "Autre choix\u00a0: Symfonium <a> : b"
        assert i18n.typeset("« ici » ?") == "«\u00a0ici\u00a0»\u00a0?"
    with i18n.speaking("en"):
        assert i18n.page("[[Autre choix : Symfonium]]") == "Another choice: Symfonium"
    assert not [t for t in texts.all_texts() if "\u00a0" in t]


def site_files(*suffixes):
    return {p: p.read_text(encoding="utf-8") for p in sorted(texts.SITE.rglob("*"))
            if p.suffix in suffixes and p.parent.name != "vendor"}


def test_pages_sans_emoji():
    """L'interface n'a que ses icônes ; les émojis ne servent qu'à lire les messages du serveur."""
    files = site_files(".html", ".js", ".css", ".svg")
    assert len(files) > 40
    for path, text in files.items():
        for line in text.splitlines():
            if re.search("[\u2600-\u27bf\u2b00-\u2bff\U0001f000-\U0001faff]", line):
                assert path.name == "icons.js" and re.match(r'(export )?const (MARKS|OURS) =|  "', line), line


def test_icones_presentes():
    have = set(re.findall(r'<symbol id="i-([\w-]+)"', (texts.SITE / "icons.svg").read_text(encoding="utf-8")))
    code = "\n".join(site_files(".html", ".js").values())
    used = set(re.findall(r'href="#i-([\w-]+)"', code))
    for call in re.findall(r'\b(?:icon|coverHtml|headHtml|tile)\((.*)', code):     # icon(x ? "one" : "repeat")
        used |= set(re.findall(r'"([\w-]+)"', call)) & have
    used |= set(re.findall(r'\bicon\("([\w-]+)"', code))
    marks = marks_of_the_page()
    used |= {v.split()[0] for v in re.findall(r': "([a-z ]+)"', marks)}
    assert used <= have, used - have
    assert have <= used, have - used


def marks_of_the_page():
    code = (texts.SITE / "js/common/icons.js").read_text(encoding="utf-8")
    return code[code.index("const MARKS"):code.index("const markRe")]


def test_emojis_du_serveur_connus():
    """Tout émoji écrit par le serveur est changé en icône, ou retiré, par la page."""
    marks = marks_of_the_page()
    for path in texts.LYRA.rglob("*.py"):
        for text in texts.in_python(path):
            for c in re.findall("[\u2600-\u27bf\u2b00-\u2bff\U0001f000-\U0001faff]", text):
                assert c in marks, (path.name, c, text)


def test_pages_sans_code_en_attribut():
    """Ni onclick="…" ni style="…" figé : le code est dans js/, l'apparence dans css/."""
    for path, text in site_files(".html", ".js").items():
        assert not re.search(r"<[^>]*\son\w+=", text), path.name
        for style in re.findall(r'style="([^"]*)', text):
            assert "${" in style, (path.name, style)            # une valeur calculée
