"""L'assistant de démarrage, dans le navigateur.

Il prend la place du site tant qu'aucun compte Navidrome n'est réglé : langue,
compte administrateur, dossier de musique, téléchargements, présentation. À la
fin il écrit le fichier de réglages et relance Lyrathek : l'assistant n'existe plus.

Un inconnu qui trouverait le serveur avant son propriétaire ne peut rien faire :
il faut le code de démarrage, écrit dans le journal et dans le dossier de
données, avec un lien prêt à ouvrir.
"""
import hmac
import json
import os
import re
import secrets
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__, config, core, files, i18n, navidrome
from .i18n import tr

PAGE = Path(__file__).resolve().parent / "setup.html"
CODE_FILE = config.DATA_DIR / "setup-code"
DEFAULT_URL = config.INCLUDED_NAVIDROME or "http://localhost:4533"
CLAIM_FILE = config.DATA_DIR / "navidrome-service.json"      # voir claim()
USER_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,29}$")
MAX_FAILS = 20                       # codes faux en 15 minutes, tous visiteurs confondus

_LOCK = threading.Lock()
_FAILS = []
_DONE = threading.Event()


class Problem(Exception):
    """Une réponse à corriger : l'étape de l'assistant, et ce qu'il faut faire."""
    def __init__(self, step, text):
        super().__init__(text)
        self.step = step


def code():
    """Le code de démarrage, gardé d'un redémarrage à l'autre."""
    try:
        value = CODE_FILE.read_text(encoding="ascii").strip()
        if len(value) >= 12:
            return value
    except FileNotFoundError:
        pass
    value = secrets.token_hex(8)
    with open(os.open(CODE_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write(value)
    return value


def code_ok(given):
    now = time.time()
    with _LOCK:
        _FAILS[:] = [t for t in _FAILS if now - t < 900]
        if len(_FAILS) >= MAX_FAILS:
            return False
        if hmac.compare_digest(str(given or "").strip().encode(), code().encode()):
            return True
        _FAILS.append(now)
        return False


def claim():
    """Prend tout de suite le Navidrome livré avec Lyrathek : son premier compte est le
    compte de service. L'assistant y ajoutera celui de l'administrateur."""
    while not _DONE.is_set():
        new = navidrome.is_new(DEFAULT_URL)
        if new is False:
            return
        if new:
            name, secret = _service_names()
            with open(os.open(CLAIM_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
                json.dump([name, secret], f)
            try:
                navidrome.create_first(DEFAULT_URL, name, secret)
                print("[assistant] Navidrome est réservé à Lyrathek", flush=True)
                return
            except OSError as e:
                print(f"[assistant] Navidrome : {e}", flush=True)
        time.sleep(1)


def claimed(url):
    """Le compte de service créé par claim() sur ce Navidrome, ou None."""
    try:
        name, secret = json.loads(CLAIM_FILE.read_text())
        return (name, secret) if url == DEFAULT_URL and _login(url, name, secret) else None
    except (OSError, ValueError):
        return None


def state():
    """Ce que l'assistant sait déjà, pour préremplir la page."""
    url = config.NAVIDROME_URL or DEFAULT_URL
    new = navidrome.is_new(url)
    ours = new is True or (new is None and bool(config.INCLUDED_NAVIDROME)) or bool(claimed(url))
    return {"url": url if new is not None or config.NAVIDROME_URL else "", "included": ours,
            "music": str(config.MUSIC_DIR), "music_ok": not config.music_problems(config.MUSIC_DIR),
            "music_locked": config.fixed("LYRA_MUSIC_DIR"),
            "downloads_locked": config.fixed("LYRA_DOWNLOADS"), "downloads": config.DOWNLOADS,
            "mode": config.MODE, "listen": config.LISTEN_URL,
            "hourly_user": config.HOURLY_USER, "hourly_total": config.HOURLY_TOTAL,
            "version": __version__}


def _web_address(value, step, text):
    value = (value or "").strip().rstrip("/")
    p = urllib.parse.urlparse(value)
    if p.scheme not in ("http", "https") or not p.netloc or re.search(r"\s", value):
        raise Problem(step, text)
    return value


def check_account(b):
    """(adresse, identifiant, mot de passe, Navidrome neuf ?), vérifiés sans rien créer."""
    user, password = (b.get("user") or "").strip(), b.get("password") or ""
    if b.get("included"):
        url = config.NAVIDROME_URL or DEFAULT_URL
    else:
        url = _web_address(b.get("url"), "account", tr(
            "L'adresse de Navidrome doit ressembler à http://192.0.2.10:4533."))
    new = navidrome.is_new(url)
    if new is None:
        raise Problem("account", tr("Aucun Navidrome ne répond à {url}. Vérifie qu'il est démarré "
                                    "et que l'adresse est la bonne.", url=url))
    new = new or bool(b.get("included") and claimed(url))
    if new:
        user = user.lower()
        if not USER_RE.match(user):
            raise Problem("account", tr("Identifiant : 3 à 30 caractères, lettres minuscules, "
                                        "chiffres, point, tiret (ex. « marie » ou « marie.d »)."))
        if len(password) < 8:
            raise Problem("account", tr("Mot de passe : 8 caractères minimum."))
        return url, user, password, True
    if not user or not password:
        raise Problem("account", tr("Identifiant et mot de passe requis."))
    if re.search(r"[\r\n\0]", user + password):
        raise Problem("account", tr("Identifiant ou mot de passe incorrect."))
    me = _login(url, user, password)
    if not me:
        raise Problem("account", tr("Navidrome refuse cet identifiant ou ce mot de passe."))
    if not me.get("isAdmin"):
        raise Problem("account", tr("Le compte « {user} » n'est pas administrateur dans Navidrome. "
                                    "Donne un compte administrateur.", user=user))
    return url, user, password, False


def _inside(folder, path):
    """Ce morceau de Navidrome est-il dans `folder` ? Navidrome donne un chemin relatif
    à son propre dossier (complet avant la 0.55), qui peut contenir celui-ci."""
    parts = Path(path).parts
    return any(os.path.isfile(folder.joinpath(*parts[i:]))
               for i in range(1 if Path(path).is_absolute() else 0, len(parts)))


def check_music(b, account=None):
    """Le dossier de musique, et un doute éventuel : des dossiers déjà là sont fermés à
    Lyrathek, ou Navidrome a des morceaux dont aucun de ceux qu'on regarde n'est ici."""
    folder = config.MUSIC_DIR if config.fixed("LYRA_MUSIC_DIR") else Path((b.get("music") or "").strip())
    if not folder.is_absolute():
        raise Problem("music", tr("Écris le chemin complet du dossier, par exemple /music."))
    if not folder.is_dir():
        raise Problem("music", tr("Le dossier {folder} n'existe pas sur ce serveur. Crée-le, ou "
                                  "branche le disque, puis réessaie.", folder=folder))
    if config.music_problems(folder):
        st = folder.stat()
        raise Problem("music", tr("Lyrathek n'a pas le droit d'écrire dans {folder}. Ce dossier appartient "
                                  "au compte {owner} et Lyrathek tourne avec le compte {me}. Donne-lui ce "
                                  "droit, puis réessaie.", folder=folder, owner=f"{st.st_uid}:{st.st_gid}",
                                  me=f"{os.geteuid()}:{os.getegid()}"))
    for own in (config.TRASH_DIR, config.DATA_DIR):
        if own.resolve().is_relative_to(folder.resolve()):
            raise Problem("music", tr("Ce dossier contient les données de Lyrathek. Choisis un dossier "
                                      "qui ne sert qu'à la musique."))
    doubts = []
    folders = [d for d in folder.iterdir() if d.is_dir() and not d.name.startswith(".")
               and d.name != "lost+found"]
    locked = [d.name for d in folders if not os.access(d, os.W_OK | os.X_OK)]
    if locked:
        doubts.append(tr("Lyrathek ne peut pas écrire dans {n} dossiers déjà là, dont « {name} ». Il ne "
                         "pourra rien y ajouter ni en retirer.", n=len(locked), name=min(locked)))
    if account and not account[3]:
        url, user, password, _new = account
        try:
            token = _login(url, user, password)["token"]
            songs = navidrome.request(url, "/api/song?_start=0&_end=20", token=token) or []
        except (OSError, ValueError, KeyError, TypeError) as e:
            print(f"[assistant] morceaux de Navidrome illisibles : {e}", flush=True)
            songs = []
        paths = [s["path"] for s in songs if s.get("path") and not s.get("missing")]
        if paths and not any(_inside(folder, p) for p in paths):
            better = next((d for d in folders if any(_inside(d, p) for p in paths)), None)
            doubts.append(tr("Navidrome lit plutôt le dossier {better}.", better=better) if better
                          else tr("Aucun morceau de Navidrome n'est dans {folder}. Ce n'est sans doute "
                                  "pas le dossier qu'il lit : tes nouveaux morceaux n'y apparaîtraient "
                                  "pas.", folder=folder))
    return folder, " ".join(doubts) or None


_LOGINS = {}


def _login(url, user, password):
    """navidrome.login, en gardant ce qui a réussi : Navidrome refuse plus de cinq
    connexions en vingt secondes, et l'assistant revérifie tout à chaque étape."""
    key = (url, user, password)
    if key not in _LOGINS:
        got = navidrome.login(*key)
        if not got:
            return got
        _LOGINS[key] = got
    return _LOGINS[key]


def _service_names():
    return f"lyra-service-{secrets.token_hex(2)}", secrets.token_urlsafe(24)


def _add_admin(url, service, user, password):
    """Le compte de l'administrateur, dans un Navidrome déjà réservé par claim()."""
    token = _login(url, *service)["token"]
    try:
        navidrome.request(url, "/api/user", {"userName": user, "name": user, "password": password,
                                             "isAdmin": True}, token)
    except urllib.error.HTTPError:
        if not _login(url, user, password):    # sinon : essai précédent interrompu
            raise


def _service_account(url, admin, password):
    """Compte réservé à Lyrathek dans un Navidrome neuf : changer le mot de passe de
    l'administrateur n'arrêtera pas Lyrathek."""
    token = _login(url, admin, password)["token"]
    name, secret = _service_names()
    navidrome.request(url, "/api/user", {"userName": name, "name": "Lyrathek", "password": secret,
                                         "isAdmin": True}, token)
    return name, secret


def finish(b):
    """Vérifie tout, crée le compte s'il le faut, écrit les réglages."""
    account = check_account(b)
    folder, doubt = check_music(b, account)
    if doubt and not b.get("music_sure"):
        raise Problem("music", doubt)
    listen = (b.get("listen") or "").strip()
    if listen:
        listen = _web_address(listen, "look", tr(
            "L'adresse pour les applications doit commencer par http:// ou https://."))
    url, user, password, new = account
    service = (user, password)
    ours = claimed(url) if new else None
    if ours:
        service = ours
        _add_admin(url, service, user, password)
    elif new:
        navidrome.create_first(url, user, password)
        service = _service_account(url, user, password)
    values = {"LYRA_NAVIDROME_URL": url, "LYRA_NAVIDROME_USER": service[0],
              "LYRA_NAVIDROME_PASSWORD": service[1], "LYRA_ADMINS": user.lower(),
              "LYRA_MUSIC_DIR": str(folder), "LYRA_LANGUAGE": i18n.lang(),
              "LYRA_MODE": "simple" if b.get("mode") == "simple" else "full",
              "LYRA_DOWNLOADS": "1" if b.get("downloads") is True else "0",
              "LYRA_LISTEN_URL": listen}
    config.save({k: v for k, v in values.items() if not config.fixed(k)})
    CODE_FILE.unlink(missing_ok=True)
    CLAIM_FILE.unlink(missing_ok=True)
    print(f"[assistant] terminé : administrateur {user}, musique {folder}", flush=True)
    return {"ok": True, "user": user.lower()}


class Handler(BaseHTTPRequestHandler):
    server_version = "LyraWeb"

    def log_message(self, fmt, *args):
        # Sans les paramètres de l'adresse : le code de démarrage peut y être
        if self.path.startswith("/api/status"):
            return
        line = re.sub(r"\?\S*", "", str(args[0])) if args else ""
        print(f"[assistant] {self.client_address[0]} {line}", flush=True)

    def _send(self, status, body, ctype="application/json; charset=utf-8", headers=None):
        if isinstance(body, dict):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in {"Cache-Control": "no-store", **(headers or {})}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _set_lang(self):
        picked = re.search(r"(?:^|;\s*)lyra_lang=(\w\w)", self.headers.get("Cookie") or "")
        i18n.set_lang((picked and picked[1]) or config.LANGUAGE
                      or i18n.from_header(self.headers.get("Accept-Language")))

    def do_GET(self):
        self._set_lang()
        url = urllib.parse.urlparse(self.path)
        if url.path == "/":
            return self._send(200, i18n.page(PAGE.read_text(encoding="utf-8")),
                              "text/html; charset=utf-8")
        if served := files.find(url.path):
            return self._send(200, *served)
        if url.path == "/icon.svg":
            from .web import ICON
            return self._send(200, ICON, "image/svg+xml")
        if url.path == "/api/status":            # pour la supervision
            return self._send(200, {"status": "setup", "version": __version__})
        if url.path.startswith("/api/"):
            return self._send(503, {"error": tr("Lyrathek n'est pas encore installé."), "setup": True})
        return self._send(303, "", "text/plain; charset=utf-8", {"Location": "/"})

    def do_POST(self):
        self._set_lang()
        if self.headers.get("X-Lyra") != "1":
            return self._send(403, {"error": tr("requête refusée")})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 64 * 1024:
                raise ValueError
            b = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(b, dict):
                raise ValueError
        except ValueError:
            return self._send(400, {"error": tr("requête refusée")})
        if not code_ok(b.get("code")):
            return self._send(403, {"error": tr("Ce code de démarrage n'est pas le bon."),
                                    "step": "code"})
        try:
            return self._send(200, self.answer(self.path, b))
        except Problem as e:
            return self._send(400, {"error": str(e), "step": e.step})
        except (urllib.error.URLError, TimeoutError) as e:
            print(f"[assistant] Navidrome : {e}", flush=True)
            return self._send(502, {"error": tr("Navidrome n'a pas accepté la demande. Réessaie dans "
                                                "un instant."), "step": "account"})
        except OSError as e:
            print(f"[assistant] {e}", flush=True)
            return self._send(500, {"error": tr("Lyrathek n'a pas le droit d'écrire dans {file}.",
                                                file=config.CONFIG_FILE)})
        except Exception:
            traceback.print_exc()
            return self._send(500, {"error": tr("erreur serveur")})

    def answer(self, path, b):
        if path == "/api/setup/state":
            return state()
        if path == "/api/setup/account":
            return {"ok": True, "new": check_account(b)[3]}
        if path == "/api/setup/music":
            _folder, doubt = check_music(b, check_account(b))
            return {"ok": True, "doubt": doubt}
        if path == "/api/setup/test":
            why = core.test_download()
            return {"ok": not why, "why": why}
        if path == "/api/setup/finish":
            with _LOCK:
                if _DONE.is_set():
                    raise Problem("code", tr("Lyrathek est déjà installé."))
                res = finish(b)
                _DONE.set()
            return res
        raise Problem("code", tr("requête refusée"))


def link(value):
    """Adresse de l'assistant, avec le code. {ip} si l'adresse du serveur n'est pas réglée."""
    return f"{config.PUBLIC_URL or f'http://{{ip}}:{config.PORT}'}/?code={value}"


def main():
    value = code()
    server = ThreadingHTTPServer((config.BIND, config.PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if config.INCLUDED_NAVIDROME:
        threading.Thread(target=claim, daemon=True).start()
    print(f"\n  Lyrathek {__version__} est prêt à être installé. Ouvre cette adresse :\n\n"
          f"    {link(value).replace('{ip}', '<adresse du serveur>')}\n\n"
          f"  Code de démarrage : {value} (gardé dans {CODE_FILE})\n", flush=True)
    _DONE.wait()
    time.sleep(1)                                # la dernière réponse part d'abord
    server.shutdown()
    server.server_close()
    print("[assistant] Lyrathek redémarre avec ses réglages.", flush=True)
    os.execv(sys.executable, [sys.executable, *sys.orig_argv[1:]])
