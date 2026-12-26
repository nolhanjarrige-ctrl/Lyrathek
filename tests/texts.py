"""Relève tous les textes à traduire : tr() et mark() en Python, [[…]] dans les pages, T`…` dans leurs modules."""
import ast
import re
from pathlib import Path

from lyra import i18n

LYRA = Path(i18n.__file__).parent
SITE = LYRA / "site"


def in_python(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("tr", "mark") \
                and n.args and isinstance(n.args[0], ast.Constant):
            yield n.args[0].value


def in_page(path):
    for m in re.finditer(r"\[\[(.+?)\]\]", path.read_text(encoding="utf-8"), re.S):
        yield i18n.key_of(m[1])


def in_module(path):
    code = path.read_text(encoding="utf-8")
    for m in re.finditer(r"\bT`", code):
        yield _template(code, m.end())


def _template(code, i):
    """Clé du gabarit T`…` qui commence en i : chaque ${…} devient {0}, {1}…"""
    out, n = "", 0
    while code[i] != "`":
        if code.startswith("${", i):
            i, depth = i + 2, 1
            while depth:
                if code[i] == "`":                       # gabarit dans l'expression
                    i = _skip(code, i + 1)
                depth += {"{": 1, "}": -1}.get(code[i], 0)
                i += 1
            out, n = out + f"{{{n}}}", n + 1
        elif code[i] == "\\":
            out, i = out + {"n": "\n"}.get(code[i + 1], code[i + 1]), i + 2
        else:
            out, i = out + code[i], i + 1
    return out


def _skip(code, i):
    while code[i] != "`":
        if code.startswith("${", i):
            i, depth = i + 2, 1
            while depth:
                if code[i] == "`":
                    i = _skip(code, i + 1)
                depth += {"{": 1, "}": -1}.get(code[i], 0)
                i += 1
        else:
            i += 2 if code[i] == "\\" else 1
    return i + 1


def all_texts():
    out = {}
    for pattern, read in (("**/*.py", in_python), ("site/*.html", in_page), ("site/js/**/*.js", in_module)):
        for path in sorted(LYRA.glob(pattern)):
            for text in read(path):
                out.setdefault(text, path.name)
    return out
