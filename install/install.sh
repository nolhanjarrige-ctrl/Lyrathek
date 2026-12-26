#!/usr/bin/env bash
# Installe Lyrathek, ou le met à jour, sur Debian 12 ou plus récent (ou Ubuntu 24.04).
# Lancé en root depuis le dossier du code : bash install/install.sh
#
# Réglages possibles, en variables ou dans un fichier donné par LYRA_ANSWERS :
#   LYRA_WITH_NAVIDROME=1     installer aussi Navidrome (0 : il est ailleurs)
#   LYRA_NAVIDROME_USER, LYRA_NAVIDROME_PASSWORD…   tout réglage de lyra.env,
#                             pour une installation sans assistant
#   LYRA_UID, LYRA_GID        numéros du compte lyra : ceux du propriétaire d'un dossier
#                             de musique déjà rempli, monté sur /music
# shellcheck disable=SC1090,SC1091,SC1111,SC2317,SC2329
set -euo pipefail
umask 022

export SRC; SRC=$(cd "$(dirname "$0")/.." && pwd)
if [ -n "${LYRA_ANSWERS:-}" ]; then set -a; . "$LYRA_ANSWERS"; set +a; fi
set -a                                       # les étapes tournent chacune dans leur bash
. "$SRC/install/common.sh"

NAVIDROME_VERSION=0.66.0
NAVIDROME_URL_BASE=${LYRA_NAVIDROME_DOWNLOAD:-https://github.com/navidrome/navidrome/releases/download}
SHA_amd64=9bf912b5a9ea11cde8346ac2fae3b95091c2734c94de6d8e2c64f5928d0a5777
SHA_arm64=c3563b6eed45480cacf788a902f546ea40d9659f5ba617e8225cefd8e8c96c05

LOG=$R/var/log/lyra-install.log
: > "$LOG"; chmod 600 "$LOG"

# step "texte" "text" fonction : une ligne à l'écran, le détail dans le journal. La
# fonction tourne dans un bash à part, pour s'arrêter à sa première erreur
step() {
  local text; text=$(t "$1" "$2"); shift 2
  printf '  … %s' "$text"
  if bash -euo pipefail -c "$1" >>"$LOG" 2>&1; then printf '\r  ✓ %s\n' "$text"; return 0; fi
  printf '\r  ✗ %s\n\n' "$text"; tail -n 15 "$LOG" | sed 's/^/    /'
  printf '\n'; say "Détail complet : $LOG" "Full log: $LOG"
  return 1
}

[ "$(id -u)" = 0 ] || die "Lance cette commande en root." "Run this command as root."
command -v apt-get >/dev/null && [ -d "$R/run/systemd/system" ] ||
  die "Lyrathek s'installe sur Debian ou Ubuntu, avec systemd." "Lyrathek installs on Debian or Ubuntu, with systemd."
ARCH=$(dpkg --print-architecture)
case "$ARCH" in amd64|arm64) ;; *) die "Processeur non pris en charge : $ARCH." "Unsupported processor: $ARCH." ;; esac

# Une mise à jour coupée : la finir ou l'annuler d'abord
if [ -e "$RUNNING" ]; then resume_update || true; fi
FIRST=1; [ -e "$BASE/current" ] && FIRST=0
VERSION=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$SRC/lyra/__init__.py")
ID=$VERSION-$(cd "$SRC" && find . -type f ! -path './.git/*' ! -path './venv/*' ! -path './.venv/*' ! -name .complet \
  ! -name '*.pyc' -print0 | sort -z | xargs -0 sha256sum | sha256sum | cut -c1-8)
NEW=$BASE/versions/$ID
# La même version est déjà active, au besoin déjà reconstruite (un « b » de plus à chaque fois)
CUR=$(target current)
if [ $FIRST = 0 ] && [[ $CUR =~ ^"$NEW"b*$ ]]; then
  if ! venv_ok "$CUR"; then
    say "Python a changé sur ce serveur : Lyrathek est reconstruit." "Python has changed on this server: Lyrathek is being rebuilt."
    NEW=${CUR}b                                # à côté : l'ancienne reste si ça échoue
  elif [ -n "${LYRA_FORCE:-}" ] || ! ytdlp_ok; then NEW=$CUR
  else say "Lyrathek $VERSION est déjà à jour." "Lyrathek $VERSION is already up to date."; exit 0; fi
fi

packages() {
  export DEBIAN_FRONTEND=noninteractive
  apt-get update
  apt-get install -y --no-install-recommends ca-certificates curl ffmpeg python3 python3-venv tzdata
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' ||
    { echo "Python 3.11 ou plus récent est nécessaire."; return 1; }
}

accounts() {
  # Un numéro imposé peut être celui d'un compte de Debian (33 = www-data) : d'où --non-unique
  getent group lyra || groupadd --system ${LYRA_GID:+--non-unique --gid "$LYRA_GID"} lyra
  id lyra || useradd --system ${LYRA_UID:+--non-unique --uid "$LYRA_UID"} --gid lyra --home-dir "$DATA" \
    --shell /usr/sbin/nologin lyra
  id lyra-ytdlp || useradd --system --user-group --home-dir /nonexistent --shell /usr/sbin/nologin lyra-ytdlp
  install -d -m 755 "$BASE" "$BASE/versions"
  install -d -m 700 -o lyra -g lyra "$DATA" "$R/etc/lyra"
  # La musique : seul le dossier lui-même, jamais ce qu'il contient
  [ -d "$MUSIC" ] || install -d -m 755 -o lyra -g lyra "$MUSIC"
  if [ -n "${LYRA_UID:-}" ]; then              # un dossier du serveur : rien n'y change
    runuser -u lyra -- test -w "$MUSIC" ||
      { echo "Lyrathek ne peut pas écrire dans le dossier de musique. / Lyrathek cannot write to the music folder."; return 1; }
  elif [ $FIRST = 1 ]; then
    rmdir "$MUSIC/lost+found" 2>/dev/null || true  # disque neuf : Navidrome ne peut pas le lire
    if [ "$(stat -c %u "$MUSIC")" = 0 ]; then chown lyra:lyra "$MUSIC"; fi
  fi
  if ! [ -f "$ENV_FILE" ]; then
    install -m 600 -o lyra -g lyra "$SRC/lyra.env.example" "$ENV_FILE"
  fi
}

code() {
  if ! [ -f "$NEW/.complet" ] || ! venv_ok "$NEW"; then
    trap 'rm -rf "$NEW"' EXIT                  # échec : ne pas laisser un dossier à moitié rempli
    rm -rf "$NEW"; mkdir -p "$NEW"
    tar -C "$SRC" --exclude=.git --exclude=__pycache__ --exclude=./venv --exclude=./.venv --exclude=./.complet \
      --owner=0 --group=0 --no-same-permissions -cf - . | tar -C "$NEW" --no-same-owner -xf -
    chmod -R u=rwX,go=rX "$NEW"
    python3 -m venv "$NEW/venv"
    "$NEW/venv/bin/python" -m pip install --no-cache-dir --disable-pip-version-check --prefer-binary \
      -r "$NEW/requirements.txt"
    "$NEW/venv/bin/python" -m compileall -q "$NEW/lyra"
    touch "$NEW/.complet"
    trap - EXIT
  fi
}

ytdlp() {
  ytdlp_ok && return 0
  trap 'rm -rf "$BASE/yt-dlp"' EXIT
  rm -rf "$BASE/yt-dlp"
  install -d -o lyra-ytdlp -g lyra-ytdlp "$BASE/yt-dlp"
  runuser -u lyra-ytdlp -- python3 -m venv "$BASE/yt-dlp"
  runuser -u lyra-ytdlp -- "$BASE/yt-dlp/bin/python" -m pip install --no-cache-dir \
    --disable-pip-version-check --prefer-binary -r "$NEW/requirements-ytdlp.txt"
  "$BASE/yt-dlp/bin/yt-dlp" --version
  trap - EXIT
}

navidrome_install() {
  local have deb sum
  have=$(dpkg-query -W -f '${Version}' navidrome 2>/dev/null || true)
  if [ -n "$have" ] && ! [ -f "$ND_MARK" ]; then
    echo "Navidrome $have était déjà là : Lyrathek n'y touche pas."; return 0
  fi
  # Jamais de retour à une version plus ancienne : sa base ne s'ouvrirait plus
  if [ -n "$have" ] && dpkg --compare-versions "$have" ge "$NAVIDROME_VERSION"; then return 0; fi
  touch "$ND_MARK"
  if [ -n "$have" ]; then
    runuser -u navidrome -- navidrome backup create --configfile "$ND_TOML" --nobanner
  fi
  sum=SHA_$ARCH; deb=$(mktemp --suffix=.deb)
  curl -fsSL --retry 3 -o "$deb" \
    "$NAVIDROME_URL_BASE/v$NAVIDROME_VERSION/navidrome_${NAVIDROME_VERSION}_linux_$ARCH.deb"
  echo "${!sum}  $deb" | sha256sum -c -
  chmod 644 "$deb"
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "$deb"
  rm -f "$deb"
  if [ -z "$have" ]; then
    # Fermé au réseau jusqu'à la création de l'administrateur : sinon le premier
    # venu pourrait le créer à sa place (voir « lyra open-navidrome »)
    cat > "$ND_TOML" <<'T'
# Réglages de Navidrome, écrits par Lyrathek à l'installation.
# Toutes les options : https://www.navidrome.org/docs/usage/configuration/options/
MusicFolder = "/music"
DataFolder = "/var/lib/navidrome"
Address = "127.0.0.1"
EnableSharing = true
EnableInsightsCollector = false

[Backup]
Path = "/var/lib/navidrome/backup"
Schedule = "0 3 * * *"
Count = 7
T
    install -d -m 700 -o navidrome -g navidrome "$ND_DATA/backup"
    [ -z "${LYRA_UID:-}" ] || usermod -aG lyra navidrome   # lire un dossier réservé à son groupe
    systemctl enable navidrome
    systemctl restart navidrome
  fi
}

answers() {
  # Les réglages donnés en variables rejoignent le fichier, une seule fois
  cd "$NEW"
  env LYRA_CONFIG="$ENV_FILE" venv/bin/python - <<'P'
import os
from pathlib import Path
from lyra import config
known = {m.lstrip("# ").split("=")[0] for m in Path("lyra.env.example").read_text(encoding="utf-8").splitlines()
         if m.lstrip("# ").startswith("LYRA_") and "=" in m}
got = {k: v for k, v in os.environ.items() if k in known and v and k != "LYRA_MUSIC_DIR"}
if got.get("LYRA_NAVIDROME_USER") and got.get("LYRA_NAVIDROME_PASSWORD"):
    got.setdefault("LYRA_NAVIDROME_URL", "http://localhost:4533")
if got:
    config.save(got)
P
  chown lyra:lyra "$ENV_FILE"; chmod 600 "$ENV_FILE"
}

start() { restart_lyra; }

saving() { save_before "$NEW"; }

prune() {
  local v
  for v in "$BASE"/versions/*; do
    case "$v" in "$NEW"|"$(target previous)") ;; *) rm -rf "$v" ;; esac
  done
}

# shellcheck disable=SC2046
export -f $(compgen -A function)
if [ $FIRST = 1 ]; then say "Installation de Lyrathek $VERSION (quelques minutes)" "Installing Lyrathek $VERSION (a few minutes)"
else say "Mise à jour vers Lyrathek $VERSION" "Updating to Lyrathek $VERSION"; fi

step "Programmes nécessaires" "Required programs" packages || exit 1
step "Comptes et dossiers" "Accounts and folders" accounts || exit 1
step "Lyrathek" "Lyrathek" code || exit 1
step "yt-dlp" "yt-dlp" ytdlp || exit 1

if [ $FIRST = 1 ]; then
  if [ "${LYRA_WITH_NAVIDROME:-1}" = 1 ]; then
    step "Navidrome $NAVIDROME_VERSION" "Navidrome $NAVIDROME_VERSION" navidrome_install || exit 1
  fi
  step "Réglages" "Settings" answers || exit 1
  printf 'aucune\n\n\n\n' > "$RUNNING"        # coupée ici : rien à quoi revenir
  activate "$NEW"
  if ! { step "Démarrage automatique" "Automatic start" units && step "Démarrage de Lyrathek" "Starting Lyrathek" start; }; then
    journalctl -u lyra -n 15 --no-pager | sed 's/^/    /'
    rm -f "$BASE/current" "$RUNNING"           # relancer l'installation reprend au début
    exit 1
  fi
  rm -f "$RUNNING"
  if [ -f "$ND_MARK" ]; then systemctl start --no-block lyra-navidrome-open.service; fi
else
  if [ -f "$ND_MARK" ]; then
    step "Navidrome $NAVIDROME_VERSION" "Navidrome $NAVIDROME_VERSION" navidrome_install || exit 1
  fi
  trap '' HUP INT PIPE                         # fenêtre fermée : aller au bout quand même
  begin_update "$NEW"
  systemctl stop lyra                          # avant la sauvegarde : rien ne se perd entre les deux
  if ! step "Sauvegarde des données" "Backing up the data" saving; then
    abort_update || true                       # rien n'a changé : le site repart
    exit 1
  fi
  switch_to "$NEW"
  if step "Démarrage automatique" "Automatic start" units && step "Redémarrage de Lyrathek" "Restarting Lyrathek" start; then
    finish_update
    prune
  else
    say "La nouvelle version ne démarre pas : retour à la précédente." "The new version does not start: going back to the previous one."
    journalctl -u lyra -n 15 --no-pager | sed 's/^/    /' || true
    # 3 : la version est en cause, pas le réseau. La mise à jour automatique ne la reprendra pas
    if cancel_update; then say "Mise à jour annulée, rien n'est perdu." "Update cancelled, nothing is lost." >&2
    else say "Lyrathek ne démarre plus. Regarde « lyra logs »." "Lyrathek no longer starts. See “lyra logs”." >&2; fi
    exit 3
  fi
fi
say "Lyrathek $VERSION est prêt." "Lyrathek $VERSION is ready."
