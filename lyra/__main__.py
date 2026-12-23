"""python -m lyra : le site. python -m lyra invites … : les codes d'invitation."""
import sys


def main():
    args = sys.argv[1:]
    if not args:
        from . import web
        web.main()
    elif args[0] == "invites":
        from . import invites
        invites.main(args[1:])
    else:
        sys.exit("Usage : python -m lyra [invites new|list|revoke]")


main()
