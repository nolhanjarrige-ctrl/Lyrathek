"""Le vrai serveur, sur un port libre, devant un faux Navidrome. Les droits sont vérifiés pour chaque
adresse de routes.py : une nouvelle adresse est testée sans rien ajouter ici."""
import json
import time

import pytest

from lyra.jobs import store
from lyra.music import history
from lyra.server import auth, routes
from serveur import PASSWORD

# Une adresse ouverte à tous se décide : elle s'ajoute aussi ici
PUBLIC = {"GET /", "GET /index.html", "GET /manifest.webmanifest", "GET /icon.svg", "GET /icon-192.png",
          "GET /icon-512.png", "GET /partage", "GET /api/status", "GET /api/me", "POST /api/login",
          "POST /api/signup", "POST /api/logout", "POST /api/share"}


def where(route):
    return route.path + ("home" if route.path.endswith("/") and route.path != "/" else "")


def each(keep):
    return pytest.mark.parametrize("route", [r for r in routes.ROUTES if keep(r)],
                                   ids=lambda r: f"{r.method} {r.path}")


def test_ce_qui_est_ouvert_a_tous():
    assert {f"{r.method} {r.path}" for r in routes.ROUTES if not r.signed_in} == PUBLIC
    assert [r.path for r in routes.ROUTES if not r.form] == ["/api/share"]
    assert not [r for r in routes.ROUTES if r.admin and not r.signed_in]
    assert not [r for r in routes.ROUTES if r.path.startswith("/api/admin") and not r.admin]
    assert len({(r.method, r.path) for r in routes.ROUTES}) == len(routes.ROUTES)


@each(lambda r: r.signed_in)
def test_demande_une_connexion(ask, route):
    assert ask(route.method, where(route), None, X_Lyra="1")[0].status == 401
    r, _ = ask(route.method, where(route), None, X_Lyra="1", Cookie=f"{auth.COOKIE}=bGVh.9999999999.faux")
    assert r.status == 401


@each(lambda r: r.admin)
def test_reserve_aux_admins(ask, route):
    r, data = ask(route.method, where(route), "lea", {}, X_Lyra="1")
    assert r.status == 403 and "admin" in json.loads(data)["error"]


@each(lambda r: r.method == "POST" and r.form)
def test_refuse_un_formulaire_d_un_autre_site(ask, route):
    for user in (None, "lea", "jo"):
        r, data = ask("POST", where(route), user, {})
        assert r.status == 403 and json.loads(data) == {"error": "requête refusée"}


@each(lambda r: r.method == "GET")
def test_chaque_page_repond(ask, route):
    r, data = ask("GET", where(route), "jo")
    assert r.status == {"/partage": 303, "/api/preview": 404, "/api/admin/backup": 404}.get(route.path, 200), data
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_adresse_inconnue(ask):
    for method in ("GET", "POST"):
        assert ask(method, "/api/rien", None, X_Lyra="1")[0].status == 401
        assert ask(method, "/api/rien", "lea", X_Lyra="1")[0].status == 404
    assert ask("GET", "/api/send", "lea")[0].status == 404           # existe, mais en POST


def test_connexion_puis_deconnexion(ask):
    assert ask("POST", "/api/login", None, {"user": "lea", "pass": "faux"}, X_Lyra="1")[0].status == 401
    r, data = ask("POST", "/api/login", None, {"user": " Lea ", "pass": PASSWORD}, X_Lyra="1")
    assert r.status == 200 and json.loads(data) == {"user": "lea"}
    cookie, *flags = r.headers["Set-Cookie"].split("; ")
    assert {"HttpOnly", "SameSite=Lax", "Path=/"} <= set(flags) and "Secure" not in flags
    assert json.loads(ask("GET", "/api/me", Cookie=cookie)[1])["user"] == "lea"
    assert ask("GET", "/api/feed", Cookie=cookie)[0].status == 200
    r, _ = ask("POST", "/api/logout", None, X_Lyra="1", Cookie=cookie)
    assert r.headers["Set-Cookie"].startswith(f"{auth.COOKIE}=;") and "Max-Age=0" in r.headers["Set-Cookie"]
    r, _ = ask("POST", "/api/login", None, {"user": "lea", "pass": PASSWORD}, X_Lyra="1", X_Forwarded_Proto="https")
    assert "; Secure" in r.headers["Set-Cookie"]


def test_trop_d_essais(ask):
    for _ in range(8):
        ask("POST", "/api/login", None, {"user": "lea", "pass": "faux"}, X_Lyra="1")
    assert ask("POST", "/api/login", None, {"user": "lea", "pass": PASSWORD}, X_Lyra="1")[0].status == 429


def test_raccourci_avec_sa_cle(ask):
    key = json.loads(ask("POST", "/api/key", "lea", {}, X_Lyra="1")[1])["key"]
    assert ask("POST", "/api/share", None, {"text": "Zaz - Je veux"}, X_Lyra_Key="faux")[0].status == 401
    r, _ = ask("POST", "/api/share", None, {"text": "Zaz - Je veux"}, X_Lyra_Key=key, Content_Type="application/json")
    assert r.status == 200 and store.FEED.items("lea")[-1]["text"].endswith("Zaz - Je veux")


def test_une_erreur_de_la_personne_est_un_400(ask):
    r, data = ask("POST", "/api/send", "lea", {"text": " "}, X_Lyra="1")
    assert r.status == 400 and json.loads(data)["error"].startswith("Écris un titre")


# --- Mes ajouts --------------------------------------------------------------------
def test_mes_ajouts_malgre_ceux_des_autres(ask):
    history.save_added([{"id": str(i), "ts": time.time(), "user": "tom" if i else "lea", "artist": "A",
                         "title": str(i), "path": "x", "undone": False} for i in range(40)])
    items = json.loads(ask("GET", "/api/recent", "lea")[1])["items"]
    assert [(x["id"], x["mine"]) for x in items] == [("0", True)]
    assert ask("POST", "/api/undo", "lea", {"id": "0"}, X_Lyra="1")[0].status == 200
    assert ask("POST", "/api/undo", "lea", {"id": "39"}, X_Lyra="1")[0].status == 403
    assert [x["id"] for x in json.loads(ask("GET", "/api/recent", "jo")[1])["items"]] == [str(i) for i in range(39, 9, -1)]


def test_raccourci_dans_la_langue_du_compte(ask):
    store.KEYS.data["lea"], store.PREFS.data["lea"] = "cle", {"lang": "en"}
    assert b"nothing" in ask("POST", "/api/share", None, X_Lyra_Key="cle")[1].lower()
