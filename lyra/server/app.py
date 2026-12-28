"""Le site : reçoit chaque demande, vérifie qui la fait, et la confie à la bonne fonction (routes.py).

main() démarre tout : les tâches de fond (lyra/jobs), puis le serveur.
"""
import re
import shutil
import sys
import threading
import urllib.parse
from http.server import ThreadingHTTPServer

from .. import __version__, config, files, navidrome, stats
from ..i18n import tr
from ..jobs import arrivals, covers, listening, nightly, previews, tag_repair, work
from ..jobs.store import FEED, lang_of
from ..music import library, notify, pending, shazam_id
from . import accounts, auth, pages, routes
from .handler import BaseHandler


class Handler(BaseHandler):
    def log_message(self, fmt, *args):     # journal plus sobre
        if not self.path.startswith(("/api/feed", "/api/preview", "/api/status", "/api/music/")):
            line = re.sub(r"\?\S*", "", fmt % args)                    # pas de query (codes d'invitation…) dans le journal
            line = re.sub(r"[\x00-\x1f\x7f-\x9f]", "?", line)          # ce qu'envoie un robot n'agit pas sur le terminal
            print(f"[web] {self.client_ip()} {line}", flush=True)

    def start(self):
        """(adresse demandée, compte connecté ou None) ; choisit aussi la langue."""
        user = auth.read_cookie(self.headers.get("Cookie"))
        self.set_lang(lang_of(user))
        return urllib.parse.urlparse(self.path).path, user

    def answer(self, route, user):
        """Le seul endroit où les droits sont vérifiés."""
        if not user and (route is None or route.signed_in):
            return self.send(401, {"error": tr("connexion requise")})
        if route is None:
            return self.send(404, {"error": tr("introuvable")})
        if route.admin and user not in config.ADMINS:
            return self.send(403, {"error": tr("réservé aux admins")})
        return route.do(self, user)

    def do_GET(self):
        self.guard(self.get)

    def do_POST(self):
        self.guard(self.post)

    def get(self):
        path, user = self.start()
        if pages.wrong_address(self, path):
            return
        if served := files.find(path):
            self.send(200, *served)
            return
        self.answer(routes.find("GET", path), user)

    def post(self):
        path, user = self.start()
        if pages.wrong_address(self, path):
            return
        route = routes.find("POST", path)
        # En-tête maison obligatoire : un autre site ne peut pas l'ajouter
        # sans pré-vérification CORS (refusée) -> protège des requêtes forgées.
        if (route is None or route.form) and self.headers.get("X-Lyra") != "1":
            self.send(403, {"error": tr("requête refusée")})
            return
        self.answer(route, user)


def main():
    setup = config.needs_setup()
    bad = config.problems(setup)
    if bad:
        sys.exit("Lyrathek ne peut pas démarrer :\n" + "\n".join(f"  - {x}" for x in bad)
                 + f"\nRéglages lus dans {config.CONFIG_FILE} et dans l'environnement.")
    if setup:
        from .. import setup as assistant
        return assistant.main()
    notify.set_notifier(FEED.add)
    for old in config.TMP_DIR.iterdir():      # restes d'un arrêt en plein téléchargement
        shutil.rmtree(old, ignore_errors=True) if old.is_dir() else old.unlink(missing_ok=True)
    previews.PREVIEW_DIR.mkdir(exist_ok=True)
    previews.purge_previews()
    pending.purge_pending()
    library.start()
    work.WORK.restore()
    tag_repair.resume()
    tasks = [navidrome.first_admin, work.worker, arrivals.tracker, nightly.nightly, covers.covers_loop,
             listening.stats_loop, accounts.watch]
    if config.ARTIST_COUNTRIES:
        tasks.append(stats.countries_loop)
    for task in tasks:
        threading.Thread(target=task, daemon=True).start()
    print(f"[web] Lyrathek {__version__} sur {config.BIND}:{config.PORT} | "
          f"musique={config.MUSIC_DIR} | "
          f"admins={','.join(sorted(config.ADMINS))} | "
          f"Shazam={'oui' if shazam_id.available() else 'non'} | "
          f"inscription={'oui' if config.SIGNUP else 'non'}", flush=True)
    ThreadingHTTPServer((config.BIND, config.PORT), Handler).serve_forever()
