"""Codes d'invitation en ligne de commande.

    python -m lyra invites new                  un code sans expiration
    python -m lyra invites new --count 5        cinq codes d'un coup
    python -m lyra invites new --expires 7      expire dans 7 jours
    python -m lyra invites new --note "Léo"     avec une étiquette
    python -m lyra invites list                 état de tous les codes
    python -m lyra invites revoke CODE          retire un code non utilisé
"""
import argparse
import sys

from . import db


def cmd_new(conn, args):
    for _ in range(max(1, args.count)):
        code = db.create_invite(conn, expires_days=args.expires, note=args.note)
        exp = f"  (expire dans {args.expires} j)" if args.expires else ""
        print(code + exp)


def cmd_list(conn, args):
    rows = db.list_invites(conn)
    if not rows:
        print("Aucun code pour l'instant. Pour en créer un : python -m lyra invites new")
        return
    print(f"{'CODE':<17} {'ÉTAT':<12} {'EXPIRE':<20} {'UTILISÉ PAR':<18} NOTE")
    print("-" * 85)
    for r in rows:
        if r["used_by"]:
            etat = "utilisé"
        elif r["expires_at"] and r["expires_at"] < db.now():
            etat = "expiré"
        else:
            etat = "actif"
        exp = (r["expires_at"] or "—")[:19]
        print(f"{r['code']:<17} {etat:<12} {exp:<20} "
              f"{(r['used_by'] or '—'):<18} {r['note'] or ''}")


def cmd_revoke(conn, args):
    if db.revoke_invite(conn, args.code):
        print(f"Code {args.code} retiré.")
    else:
        print(f"Rien retiré ({args.code} introuvable ou déjà utilisé).",
              file=sys.stderr)
        sys.exit(1)


def main(argv):
    ap = argparse.ArgumentParser(prog="lyra invites", description="Codes d'invitation.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_new = sub.add_parser("new", help="Créer un ou plusieurs codes")
    p_new.add_argument("--count", type=int, default=1, help="Nombre de codes")
    p_new.add_argument("--expires", type=int, default=None, help="Expiration en jours")
    p_new.add_argument("--note", default=None, help="Étiquette libre")
    p_new.set_defaults(func=cmd_new)

    p_list = sub.add_parser("list", help="Lister tous les codes et leur état")
    p_list.set_defaults(func=cmd_list)

    p_rev = sub.add_parser("revoke", help="Retirer un code non utilisé")
    p_rev.add_argument("code")
    p_rev.set_defaults(func=cmd_revoke)

    args = ap.parse_args(argv)
    if args.cmd == "new" and args.expires is not None and not 1 <= args.expires <= 3650:
        ap.error("--expires : un nombre de jours de 1 à 3650 (sans cette option, le code n'expire pas)")
    conn = db.connect()
    args.func(conn, args)
