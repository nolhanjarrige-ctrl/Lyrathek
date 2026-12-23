import pytest

from lyra import config, navidrome, setup


@pytest.fixture
def nd(monkeypatch):
    """Un faux Navidrome : `new` = sans aucun compte."""
    s = {"new": True, "users": {}, "songs": []}

    def create_first(url, user, password):
        assert s["new"]
        s["users"][user], s["new"] = (password, True), False

    def request(url, path, body=None, token=None, timeout=15):
        if path == "/api/user":
            s["users"][body["userName"]] = (body["password"], body["isAdmin"])
        return s["songs"]
    monkeypatch.setattr(navidrome, "is_new", lambda url: s["new"])
    monkeypatch.setattr(navidrome, "create_first", create_first)
    monkeypatch.setattr(navidrome, "request", request)
    monkeypatch.setattr(navidrome, "login", lambda url, u, p: (
        {"token": "t", "isAdmin": s["users"][u][1]} if s["users"].get(u, [None])[0] == p else None))
    setup._LOGINS.clear()
    s["saved"] = {}
    monkeypatch.setattr(config, "save", s["saved"].update)
    monkeypatch.setattr(config, "fixed", lambda key: False)
    return s


def form(**kw):
    return {"included": True, "user": "Marie", "password": "motdepasse", "listen": "",
            "music": str(config.MUSIC_DIR), "mode": "simple", **kw}


def test_navidrome_neuf(nd):
    assert setup.finish(form())["user"] == "marie"
    got = nd["saved"]
    assert got["LYRA_ADMINS"] == "marie" and got["LYRA_NAVIDROME_USER"].startswith("lyra-service")
    assert nd["users"][got["LYRA_NAVIDROME_USER"]] == (got["LYRA_NAVIDROME_PASSWORD"], True)
    assert got["LYRA_DOWNLOADS"] == "0"          # jamais activé sans un oui explicite
    assert got["LYRA_MODE"] == "simple"


def test_navidrome_existant_reste_intact(nd):
    nd.update(new=False, users={"jo": ("secret", True), "bob": ("secret", False)})
    before = dict(nd["users"])
    old = dict(included=False, url="http://nas:4533/", password="secret")
    for bad in (dict(user="jo", password="faux"), dict(user="bob"), dict(user="jo", url="nas")):
        with pytest.raises(setup.Problem) as e:
            setup.finish(form(**{**old, **bad}))
        assert e.value.step == "account"
    setup.finish(form(**old, user="jo", downloads=True))
    assert nd["users"] == before
    assert nd["saved"]["LYRA_NAVIDROME_URL"] == "http://nas:4533"
    assert nd["saved"]["LYRA_NAVIDROME_USER"] == "jo" and nd["saved"]["LYRA_DOWNLOADS"] == "1"


def test_mauvais_dossier_signale(nd, tmp_path):
    nd.update(new=False, users={"jo": ("secret", True)}, songs=[{"path": "A/B/c.mp3"}])
    b = form(included=False, url="http://nas:4533", user="jo", password="secret")
    with pytest.raises(setup.Problem) as e:
        setup.finish(b)
    assert e.value.step == "music" and not nd["saved"]
    (config.MUSIC_DIR / "A/B").mkdir(parents=True)
    (config.MUSIC_DIR / "A/B/c.mp3").touch()
    setup.finish(b)
    for folder in ("musique", "/absent", str(config.DATA_DIR.parent)):
        with pytest.raises(setup.Problem):
            setup.finish({**b, "music": folder, "music_sure": True})


def test_quel_dossier_lit_navidrome(nd):
    nd.update(new=False, users={"jo": ("secret", True)}, songs=[{"path": "A/B/c.mp3"}])
    b = form(included=False, url="http://nas:4533", user="jo", password="secret")
    account = ("http://nas:4533", "jo", "secret", False)
    (config.MUSIC_DIR / "musique/A/B").mkdir(parents=True)
    (config.MUSIC_DIR / "musique/A/B/c.mp3").touch()
    assert str(config.MUSIC_DIR / "musique") in setup.check_music(b, account)[1]
    good = {**b, "music": str(config.MUSIC_DIR / "musique")}
    assert setup.check_music(good, account)[1] is None
    nd["songs"] = [{"path": "/nas/musique/A/B/c.mp3"}]              # Navidrome avant la 0.55
    assert setup.check_music(good, account)[1] is None
    nd["songs"] = [{"path": "Tout/A/B/c.mp3"}]                      # un sous-dossier du sien
    assert setup.check_music(good, account)[1] is None


def test_dossiers_fermes_signales(nd, monkeypatch):
    (config.MUSIC_DIR / "Zaz").mkdir()
    (config.MUSIC_DIR / "Angèle").mkdir()
    assert setup.check_music(form())[1] is None
    monkeypatch.setattr(setup.os, "access", lambda p, mode: p.name != "Zaz")
    assert "Zaz" in setup.check_music(form())[1]


def test_code_de_demarrage(monkeypatch):
    monkeypatch.setattr(setup, "_FAILS", [])
    good = setup.code()
    assert good == setup.code() and setup.CODE_FILE.stat().st_mode & 0o777 == 0o600
    assert setup.code_ok(good) and not setup.code_ok("") and not setup.code_ok(None)
    for _ in range(setup.MAX_FAILS):
        setup.code_ok("faux")
    assert not setup.code_ok(good)


def test_navidrome_inclus_reserve_des_le_depart(nd, monkeypatch):
    monkeypatch.setattr(config, "NAVIDROME_URL", "")
    setup.claim()                                    # avant que quiconque ouvre l'assistant
    (service, (secret, admin)), = nd["users"].items()
    assert service.startswith("lyra-service") and admin and not nd["new"]
    assert setup.CLAIM_FILE.stat().st_mode & 0o777 == 0o600
    assert setup.state()["included"]
    with pytest.raises(setup.Problem):               # les règles d'un compte neuf s'appliquent
        setup.finish(form(password="court"))
    setup.finish(form())
    assert nd["users"]["marie"] == ("motdepasse", True) and len(nd["users"]) == 2
    assert nd["saved"]["LYRA_NAVIDROME_USER"] == service
    assert nd["saved"]["LYRA_NAVIDROME_PASSWORD"] == secret and not setup.CLAIM_FILE.exists()


def test_navidrome_deja_habite_n_est_pas_reserve(nd):
    nd.update(new=False, users={"jo": ("secret", True)})
    setup.claim()
    assert list(nd["users"]) == ["jo"] and not setup.CLAIM_FILE.exists()
    assert not setup.state()["included"]
