import re

from lyra import files, i18n


def addresses(page):
    return re.findall(r'(?:href|src)="(/f/[^"]+)"', page)


def test_fichiers_des_pages():
    """Chaque fichier demandé par une page ou un module existe, dans la même version."""
    for name in ("index.html", "setup.html"):
        page = files.page(name)
        assert "{{include" not in page and "{{FILES" not in page and "{{PRELOAD" not in page
        todo, seen = addresses(page), set()
        assert len({x.split("/")[2] for x in todo}) == 1
        while todo:
            path = todo.pop()
            if path in seen:
                continue
            seen.add(path)
            data, ctype, headers = files.find(path)
            assert "immutable" in headers["Cache-Control"]
            if path.endswith(".js"):
                assert ctype.startswith("text/javascript")
                for rel in re.findall(r'^import .*?"(.+?)";$', data.decode(), re.M):
                    parts = path.split("/")[:-1]
                    for x in rel.split("/"):
                        parts = parts[:-1] if x == ".." else parts if x == "." else parts + [x]
                    todo.append("/".join(parts))
        assert any(x.endswith("/js/common/dom.js") for x in seen)
        if name == "index.html":                 # tout module sert, et est annoncé dans la page
            served = {x for x in files._served if "/js/" in x and "/js/setup/" not in x}
            assert served == {x for x in seen if x.endswith(".js")} == {
                x for x in addresses(page) if x.endswith(".js")}


def test_adresses_connues_seulement():
    base = re.search(r"/f/\w+", files.page("index.html"))[0]
    assert files.find(f"{base}/js/main.js")
    for path in (f"{base}/index.html", f"{base}/../web.py", f"{base}/js/../js/main.js", f"{base}/",
                 "/f/000000000000/js/main.js", "/f/js/main.js", f"{base}/vendor/LICENSE-qrcodejs.txt"):
        assert files.find(path) is None, path


def test_anciennes_adresses():
    for path, ctype in (("/f/inter-latin.woff2", "font/woff2"), ("/f/inter-latin-ext.woff2", "font/woff2"),
                        ("/f/fonts.css", "text/css; charset=utf-8"), ("/f/world.json", "application/json"),
                        ("/f/qrcode.js", "text/javascript; charset=utf-8")):
        data, got, _ = files.find(path)
        assert data and got == ctype


def test_empreinte_change_avec_le_contenu(tmp_path, monkeypatch):
    import shutil
    before = files.page("index.html")
    shutil.copytree(files._SITE, tmp_path / "site")
    monkeypatch.setattr(files, "_SITE", tmp_path / "site")
    assert files._read()[1]["index.html"].count(addresses(before)[0]) == 1
    with (tmp_path / "site/js/common/dom.js").open("a") as f:
        f.write("// changé")
    assert addresses(files._read()[1]["index.html"])[0] != addresses(before)[0]


def test_textes_dans_la_page():
    with i18n.speaking("en"):
        page = files.page("index.html")
    texts = re.search(r'<script type="application/json" id="texts">(.*?)</script>', page, re.S)[1]
    import json
    assert json.loads(texts)["Écouter"] and "[[" not in page.replace(texts, "") and "<" not in texts
