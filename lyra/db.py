"""Base des inscriptions (SQLite).

  - invites : les codes d'invitation (usage unique, expiration facultative) ;
  - users   : les comptes créés avec un code, et leur anniversaire s'il est donné.
"""
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from . import config

DB_PATH = config.DATA_DIR / "lyra.db"

# Alphabet sans caractères ambigus (pas de O/0, I/1/l) pour des codes lisibles.
_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def now():
    """Horodatage ISO en UTC (toujours comparable, sans surprise de fuseau)."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect():
    """Ouvre la base (la crée si absente) et garantit le schéma."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row          # accès aux colonnes par leur nom
    conn.execute("PRAGMA journal_mode=WAL")  # plus robuste en accès concurrent
    conn.execute("PRAGMA foreign_keys=ON")
    init_db(conn)
    return conn


def init_db(conn):
    """Crée les tables si elles n'existent pas (idempotent)."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS invites (
            code        TEXT PRIMARY KEY,
            created_at  TEXT NOT NULL,
            expires_at  TEXT,            -- NULL = pas d'expiration
            note        TEXT,            -- étiquette libre (pour qui / pourquoi)
            used_by     TEXT,            -- username Navidrome qui l'a consommé
            used_at     TEXT
        );

        CREATE TABLE IF NOT EXISTS users (
            navidrome_username TEXT PRIMARY KEY,
            birthday           TEXT,     -- 'YYYY-MM-DD' (ou 'MM-DD' si année inconnue)
            invite_code        TEXT,     -- code utilisé à l'inscription
            created_at         TEXT NOT NULL
        );
        """
    )
    conn.commit()


# --------------------------------------------------------------------------
# Codes d'invitation
# --------------------------------------------------------------------------
def _gen_code():
    """LYRA-XXXX-XXXX, lisible et non ambigu."""
    part = lambda: "".join(secrets.choice(_ALPHABET) for _ in range(4))
    return f"LYRA-{part()}-{part()}"


def create_invite(conn, expires_days=None, note=None):
    """Crée un code unique. expires_days=None -> pas d'expiration. Renvoie le code."""
    expires_at = None
    if expires_days:
        expires_at = (datetime.now(timezone.utc)
                      + timedelta(days=int(expires_days))).isoformat(timespec="seconds")
    # Boucle de sécurité au cas (très improbable) où le code existerait déjà.
    for _ in range(10):
        code = _gen_code()
        try:
            conn.execute(
                "INSERT INTO invites (code, created_at, expires_at, note) "
                "VALUES (?, ?, ?, ?)",
                (code, now(), expires_at, note),
            )
            conn.commit()
            return code
        except sqlite3.IntegrityError:
            continue
    raise RuntimeError("Impossible de générer un code unique")


def list_invites(conn):
    """Toutes les invitations, les plus récentes d'abord."""
    return conn.execute(
        "SELECT * FROM invites ORDER BY created_at DESC"
    ).fetchall()


def get_invite(conn, code):
    return conn.execute(
        "SELECT * FROM invites WHERE code = ?", (code,)
    ).fetchone()


def validate_invite(conn, code):
    """(ok: bool, raison: str). N'écrit rien : la consommation se fait dans consume_invite() après succès."""
    row = get_invite(conn, code or "")
    if not row:
        return False, "code inconnu"
    if row["used_by"]:
        return False, "code déjà utilisé"
    if row["expires_at"] and row["expires_at"] < now():
        return False, "code expiré"
    return True, "ok"


def consume_invite(conn, code, username):
    """Marque le code comme utilisé. À appeler SEULEMENT après création du compte."""
    conn.execute(
        "UPDATE invites SET used_by = ?, used_at = ? WHERE code = ?",
        (username, now(), code),
    )
    conn.commit()


def revoke_invite(conn, code):
    """Supprime un code non encore utilisé. Renvoie True si quelque chose a été retiré."""
    cur = conn.execute(
        "DELETE FROM invites WHERE code = ? AND used_by IS NULL", (code.strip().upper(),)
    )
    conn.commit()
    return cur.rowcount > 0


# --------------------------------------------------------------------------
# Utilisateurs
# --------------------------------------------------------------------------
def create_user(conn, navidrome_username, birthday=None,
                invite_code=None):
    """Note l'inscription. Le compte Navidrome lui-même est créé par server/accounts.py."""
    conn.execute(
        "INSERT OR REPLACE INTO users "
        "(navidrome_username, birthday, invite_code, created_at) VALUES (?, ?, ?, ?)",
        (navidrome_username, birthday, invite_code, now()),
    )
    conn.commit()


def delete_user(conn, user):
    """Oublie un compte. Son code d'invitation reste marqué comme utilisé."""
    conn.execute("DELETE FROM users WHERE navidrome_username = ?", (user,))
    conn.commit()
