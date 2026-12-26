"""python -m lyra : le site. python -m lyra <commande> : voir USAGE."""
import sys

USAGE = """Usage : python -m lyra [commande]

  (rien)                     lance le site
  invites new|list|revoke    codes d'invitation
  backup [fichier]           sauvegarde les données de Lyrathek
  restore fichier            les restaure au prochain démarrage
  link                       adresse de l'assistant de démarrage"""


def main():
    args = sys.argv[1:]
    if not args:
        from . import backup
        backup.apply_waiting()                   # avant que le site lise ses données
        from .server import app
        app.main()
    elif args[0] == "invites":
        from . import invites
        invites.main(args[1:])
    elif args[0] == "backup" and len(args) < 3:
        from . import backup, config
        config.TMP_DIR.mkdir(parents=True, exist_ok=True)
        print(backup.create(*args[1:]))
    elif args[0] == "restore" and len(args) == 2:
        from . import backup
        try:
            backup.restore(args[1])
        except (backup.Bad, OSError) as e:
            sys.exit(str(e))
    elif args[0] == "link":
        from . import config, setup
        if not config.needs_setup():
            sys.exit(1)
        print(setup.link(setup.code()))
    else:
        sys.exit(USAGE)


main()
