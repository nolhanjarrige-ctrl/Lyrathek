"""L'organisation du code : qui peut importer qui, et des noms qui existent."""
import ast
import importlib
from pathlib import Path

import pytest

import lyra

ROOT = Path(lyra.__file__).parent
FILES = {"lyra." + ".".join(p.relative_to(ROOT).with_suffix("").parts): p
         for p in ROOT.rglob("*.py") if p.name not in ("__init__.py", "__main__.py")}
TREES = {name: ast.parse(p.read_text(encoding="utf-8")) for name, p in FILES.items()}


def imports(name, nodes):
    """{nom local: module de Lyrathek}, et les modules dont on importe des noms."""
    package, modules, from_ = name.rpartition(".")[0], {}, set()
    for n in nodes:
        if isinstance(n, ast.ImportFrom) and n.level:
            base = importlib.util.resolve_name("." * n.level + (n.module or ""), package)
            for a in n.names:
                if f"{base}.{a.name}" in FILES:
                    modules[a.asname or a.name] = f"{base}.{a.name}"
                elif base in FILES:
                    from_.add(base)
    return modules, from_


@pytest.mark.parametrize("name", FILES)
def test_les_noms_des_autres_modules_existent(name):
    modules, _ = imports(name, ast.walk(TREES[name]))
    for n in ast.walk(TREES[name]):
        if isinstance(n, ast.ImportFrom) and n.level:
            assert not [a.name for a in n.names if a.name.startswith("_") and a.name != "__version__"]
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in modules:
            where = f"{FILES[name].name}:{n.lineno} {n.value.id}.{n.attr}"
            assert hasattr(importlib.import_module(modules[n.value.id]), n.attr), where
            assert not n.attr.startswith("_"), f"{where} : un nom partagé ne commence pas par _"


def test_chaque_paquet_a_sa_place():
    """music ne connaît ni la file ni le site ; jobs ne connaît pas le site ; aucune boucle."""
    forbidden = {"music": ("lyra.jobs", "lyra.server"), "jobs": ("lyra.server",)}
    graph = {}
    for name, tree in TREES.items():
        modules, from_ = imports(name, tree.body)
        graph[name] = {*modules.values(), *from_}
        for other in graph[name]:
            assert not other.startswith(forbidden.get(name.split(".")[1], ("-",))), (name, other)

    def visit(name, path):
        assert name not in path, " -> ".join([*path, name])
        for other in graph[name]:
            visit(other, [*path, name])
    for name in graph:
        visit(name, [])


def test_chaque_module_dit_ce_qu_il_contient():
    assert not [name for name, tree in TREES.items() if not ast.get_docstring(tree)]
