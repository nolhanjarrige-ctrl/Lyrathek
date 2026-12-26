"""Les comptes : qui peut s'inscrire, et la fin des sessions d'un compte disparu de Navidrome."""
import time

import pytest

from lyra import config, db, invites, navidrome
from lyra.jobs import store
from lyra.server import accounts, auth


@pytest.fixture
def nd(monkeypatch):
    """Les comptes d'un faux Navidrome."""
    names = ["admin", "Lea", "tom"]

    def native(method, path, *a, **k):
        first, last = (int(x.split("=")[1]) for x in path.partition("?")[2].split("&"))
        return [{"id": n, "userName": n, "isAdmin": n == "admin"} for n in names[first:last]]
    monkeypatch.setattr(navidrome, "native", native)
    monkeypatch.setattr(navidrome, "create_user", lambda user, *a: names.append(user))
    yield names
    for box in (store.TOKENS, store.KEYS, store.PREFS, store.FEED, store.GONE):
        box.data.clear()


def invite():
    conn = db.connect()
    try:
        return db.create_invite(conn)
    finally:
        conn.close()


def test_un_nom_d_administrateur_ne_s_obtient_pas(nd, monkeypatch):
    monkeypatch.setattr(config, "ADMINS", {"admin", "chef"})
    code = invite()
    assert "déjà pris" in accounts.signup(code, "chef", "motdepasse")
    assert "n'existe pas" in accounts.signup("LYRA-FAUX", "chef", "motdepasse")     # rien à apprendre sans code
    assert "chef" not in nd and accounts.signup(code, "zoe", "motdepasse") is None and "zoe" in nd


def test_inscription_limitee_aux_comptes_autorises(nd, monkeypatch):
    monkeypatch.setattr(config, "USERS", {"zoe"})
    code = invite()
    err = accounts.signup(code, "paul", "motdepasse")
    assert "autorisés" in err and "code" not in err.lower() and "paul" not in nd
    assert accounts.signup(code, "zoe", "motdepasse") is None                       # le code n'a pas été perdu


def sign_in(user):
    store.TOKENS.data[user] = {"t": "t", "s": "s", "ts": time.time() - 60}
    store.KEYS.data[user] = f"cle-{user}"
    store.PREFS.data[user] = {"lang": "fr"}
    return f"{auth.COOKIE}={auth.make_cookie(user)}"


def test_compte_supprime_dans_navidrome(nd):
    lea, tom = sign_in("lea"), sign_in("tom")
    accounts.close_removed()
    assert auth.read_cookie(lea) == "lea" and auth.read_cookie(tom) == "tom" and not store.GONE.data
    nd.remove("tom")
    accounts.close_removed()
    assert auth.read_cookie(lea) == "lea" and auth.user_of_key("cle-lea") == "lea"
    assert auth.read_cookie(tom) is None and auth.user_of_key("cle-tom") is None
    assert store.PREFS.data["tom"]                                   # ses données attendent son retour
    nd.append("tom")
    accounts.close_removed()
    assert auth.read_cookie(tom) is None                             # peut-être quelqu'un d'autre


def test_dans_le_doute_personne_n_est_deconnecte(nd):
    lea = sign_in("lea")
    nd[:] = []                                                       # réponse vide ou incomplète
    accounts.close_removed()
    assert auth.read_cookie(lea) == "lea"
    nd[:] = ["admin"]
    store.TOKENS.data["lea"]["ts"] = time.time() + 1                 # inscrit pendant la lecture de la liste
    accounts.close_removed()
    assert auth.read_cookie(lea) == "lea"


def test_navidrome_reparti_de_zero(nd):
    cookies = {u: sign_in(u) for u in ("lea", "tom")}
    nd[:] = ["admin"]
    accounts.close_removed()
    assert all(auth.read_cookie(c) == u for u, c in cookies.items())


def test_plus_de_mille_comptes(nd):
    nd += [f"u{i}" for i in range(2500)]
    cookie = sign_in("u2499")
    accounts.close_removed()
    assert auth.read_cookie(cookie) == "u2499" and "u2499" in accounts.nd_users()


def test_code_retire_en_minuscules(nd, capsys):
    invites.main(["revoke", f" {invite().lower()} "])
    assert "retiré" in capsys.readouterr().out
