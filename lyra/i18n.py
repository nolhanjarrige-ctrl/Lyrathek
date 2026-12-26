"""Les textes de Lyrathek dans la langue de la personne.

Le français est écrit dans le code et sert de clé ; locales/<langue>.json donne
la traduction : {"texte français": "texte traduit"}. Un texte absent du fichier
s'affiche en français ; les tests vérifient qu'il n'en manque aucun.

  - en Python : tr("Bonjour {nom}", nom=x) ;
  - dans les pages HTML (site/*.html) : [[texte]], remplacé avant l'envoi ;
  - dans leur JavaScript (site/js/) : T`Bonjour ${x}`, dont la clé est « Bonjour {0} » ;
    les traductions arrivent dans la page, à la place de {{TEXTS}}.

La langue est propre à chaque fil d'exécution : une requête du site ou un
travail de la file parle celle de la personne concernée.
"""
import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from . import config

LANGUAGES = {"fr": "Français", "en": "English"}
DEFAULT = config.LANGUAGE or "fr"
_DIR = Path(__file__).resolve().parent / "locales"
_TEXTS = {code: json.loads((_DIR / f"{code}.json").read_text(encoding="utf-8"))
          for code in LANGUAGES if code != "fr"}
_LANG = ContextVar("lyra_lang", default=DEFAULT)
_MARK = re.compile(r"\[\[(.+?)\]\]", re.S)


def lang():
    return _LANG.get()


def set_lang(code):
    _LANG.set(code if code in LANGUAGES else DEFAULT)


@contextmanager
def speaking(code):
    """Le temps du bloc, les textes sont dans cette langue."""
    token = _LANG.set(code if code in LANGUAGES else DEFAULT)
    try:
        yield
    finally:
        _LANG.reset(token)


def tr(text, /, **values):
    out = _TEXTS.get(lang(), {}).get(text, text)
    return out.format(**values) if values else out


def mark(text):
    """Texte à traduire plus tard, au moment de l'afficher : tr(TEXTE)."""
    return text


def key_of(text):
    """Clé d'un texte de page : les retours à la ligne du fichier ne comptent pas."""
    return " ".join(text.split())


def typeset(text):
    """En français, une ponctuation haute ou un guillemet ne part pas seul à la ligne."""
    if lang() != "fr":
        return text
    return re.sub(" (?=[:;?!»])", "\u00a0", text).replace("« ", "«\u00a0")


def page(text):
    """Une page HTML dans la langue en cours, avec les textes de son JavaScript."""
    texts = _TEXTS.get(lang(), {})
    head, script, code = text.partition("<script>")       # après, [[…]] serait du JavaScript
    head = _MARK.sub(lambda m: typeset(texts.get(key_of(m[1]), key_of(m[1]))), head)
    data = json.dumps(texts, ensure_ascii=False).replace("<", "\\u003c")     # reste dans sa balise
    return (head.replace("{{LANG}}", lang()) + script + code).replace("{{TEXTS}}", data)


def from_header(value):
    """Première langue connue d'un en-tête Accept-Language, ou None."""
    for part in (value or "").split(","):
        code = part.split(";")[0].strip().lower()[:2]
        if code in LANGUAGES:
            return code
    return None
