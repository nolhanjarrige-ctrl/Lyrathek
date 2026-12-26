# Fonctions communes à install.sh et à la commande lyra.
# shellcheck shell=bash disable=SC2034,SC1111
RELEASES=${LYRA_RELEASES:-https://github.com/nolhanjarrige-ctrl/Lyrathek/releases}
R=${LYRA_ROOT:-}                            # un faux serveur dans un dossier, pour les tests
BASE=$R/opt/lyra
DATA=$R/var/lib/lyra
MUSIC=$R/music
ENV_FILE=$R/etc/lyra/lyra.env
ND_TOML=$R/etc/navidrome/navidrome.toml
ND_DATA=$R/var/lib/navidrome
UPDATES=$BASE/update.json                   # résultat de la dernière mise à jour, lu par le site
REFUSED=$BASE/version-refusee               # version revenue en arrière : plus jamais d'office
SAVED=$BASE/avant-mise-a-jour               # contient le chemin des données de la version d'avant
RUNNING=$BASE/mise-a-jour-en-cours          # une mise à jour a commencé et n'est pas finie
ND_MARK=$R/etc/lyra/navidrome-inclus        # ce Navidrome a été installé par Lyrathek
CODE=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)

# setting CLÉ : lu par le code de Lyrathek lui-même, pour comprendre le fichier comme lui
setting() {
  [ -f "$ENV_FILE" ] && command -v python3 >/dev/null || return 0
  env -i PATH="$PATH" LYRA_CONFIG=/dev/null python3 -I -B -c '
import sys
sys.path.insert(0, sys.argv[1])
from lyra.config import parse
sys.stdout.reconfigure(encoding="utf-8")
with open(sys.argv[2], encoding="utf-8") as f:
    print(parse(f.read()).get(sys.argv[3], "").strip())' "$CODE" "$ENV_FILE" "$1" || true
}

UI_LANG=${LYRA_LANGUAGE:-$(setting LYRA_LANGUAGE)}
[ -n "$UI_LANG" ] || case "${LC_ALL:-${LANG:-}}" in fr*) UI_LANG=fr ;; *) UI_LANG=en ;; esac
t() { if [ "$UI_LANG" = fr ]; then printf '%s' "$1"; else printf '%s' "$2"; fi; }
# Un terminal fermé en cours de route ne doit rien interrompre : d'où « || true »
say() { printf '  %s\n' "$(t "$1" "$2")" || true; }
die() { printf '\n  ✗ %s\n' "$(t "$1" "$2")" >&2 || true; exit 1; }

# as_code version arguments… : le Python de cette version, avec le compte et les réglages du service
as_code() {
  local dir=$1; shift
  (cd "$dir" && runuser -u lyra -- env LYRA_CONFIG="$ENV_FILE" LYRA_MUSIC_DIR="$MUSIC" \
    LYRA_YTDLP="$BASE/yt-dlp/bin/yt-dlp" "$dir/venv/bin/python" "$@")
}
as_lyra() { as_code "$BASE/current" -m lyra "$@"; }

port() { local p; p=$(setting LYRA_PORT); echo "${p:-8095}"; }

# L'adresse où le site écoute, vue d'ici
site_url() {
  local host; host=$(setting LYRA_BIND)
  case "$host" in ''|0.0.0.0) host=127.0.0.1 ;; ::) host='[::1]' ;; *:*) host="[$host]" ;; esac
  echo "http://$host:$(port)"
}
site_status() { curl -s --noproxy '*' -m 8 "$1/api/status"; }

# Le site répond-il ? (secondes d'attente au plus ; inutile s'il s'arrête sans cesse)
site_up() {
  local end=$((SECONDS + ${1:-60})) url; url=$(site_url)
  while [ $SECONDS -lt $end ]; do
    case "$(site_status "$url")" in *'"status"'*) return 0 ;; esac
    [ "$(systemctl show lyra -p NRestarts --value)" -lt 3 ] || return 1
    sleep 0.3
  done
  return 1
}

# Redémarre Lyrathek en oubliant ses échecs passés, et attend que le site réponde
restart_lyra() {
  systemctl stop lyra
  systemctl reset-failed lyra 2>/dev/null || true
  systemctl start lyra && site_up 90
}

# Numéro d'une version installée (sans l'empreinte ajoutée à son dossier)
version_of() { local v; v=$(basename "$(readlink -f "$1")"); printf '%s' "${v%-*}"; }

# note résultat version : pour l'onglet Admin
note() {
  printf '{"ts": %s, "result": "%s", "version": "%s"}\n' "$(date +%s)" "$1" "$2" > "$UPDATES.tmp"
  chmod 644 "$UPDATES.tmp"; mv "$UPDATES.tmp" "$UPDATES"
}

# target current|previous : le dossier de cette version, vide s'il n'y en a pas
target() { [ ! -e "$BASE/$1" ] || readlink -f "$BASE/$1"; }

# Change la version active, d'un coup
activate() { ln -sfn "$1" "$BASE/.next" && mv -T "$BASE/.next" "$BASE/current"; }

# Les programmes Python marchent-ils ? Leurs fichiers restent, mais plus rien ne se charge,
# quand Debian passe à un autre Python (Debian 12 vers 13)
venv_ok() { "$1/venv/bin/python" -I -m pip --version >/dev/null 2>&1; }
# Jamais lancé en root : ce dossier appartient à son compte, qui le met à jour
ytdlp_version() { (cd / && runuser -u lyra-ytdlp -- env HOME=/nonexistent "$BASE/yt-dlp/bin/yt-dlp" --version); }
ytdlp_ok() { ytdlp_version >/dev/null 2>&1; }

units() {
  install -m 644 "$BASE"/current/install/systemd/* "$R/etc/systemd/system/"
  ln -sfn "$BASE/current/install/lyra" "$R/usr/local/bin/lyra"
  # « pct enter » et « pct exec » ne cherchent pas dans /usr/local/bin
  ln -sfn "$BASE/current/install/lyra" "$R/usr/bin/lyra"
  systemctl daemon-reload
  systemctl enable lyra.service lyra-ytdlp.timer lyra-update.timer lyra-update.path
  systemctl reset-failed lyra-update.service lyra-update.path 2>/dev/null || true
  systemctl start lyra-ytdlp.timer lyra-update.timer lyra-update.path
  [ -f "$UPDATES" ] || { echo null > "$UPDATES"; chmod 644 "$UPDATES"; }
  if [ -f "$ND_MARK" ] && grep -q '^Address = "127.0.0.1"' "$ND_TOML"; then
    systemctl enable --now lyra-navidrome-open.path
  fi
}

# --- Mise à jour : commencer, réussir, annuler ------------------------------------------
# Une coupure peut arriver partout. Le fichier RUNNING, écrit avant d'arrêter le site, dit
# comment finir ou annuler. Une ligne chacun : version active, version d'avant celle-ci et
# ses données, puis données sauvegardées par cette mise à jour.
begin_update() {
  local old prev kept dir
  old=$(target current); prev=$(target previous)
  kept=$(cat "$SAVED" 2>/dev/null || true)
  dir=$(setting LYRA_DATA_DIR); dir=${dir:-$DATA}/backups
  # Pas « lyra-… » : les sauvegardes de chaque nuit effacent les plus anciennes de ce nom
  printf '%s\n' "$old" "$prev" "$kept" "$dir/avant-$(basename "$1").zip" > "$RUNNING.tmp"
  sync "$RUNNING.tmp"; mv "$RUNNING.tmp" "$RUNNING"
}

read_update() {                              # -> OLD PREV KEPT ZIP
  { read -r OLD; read -r PREV; read -r KEPT; read -r ZIP; } < "$RUNNING"
}

# Site arrêté : les données ne changent plus. Avec le code de la nouvelle version : l'ancien
# Python peut ne plus marcher
save_before() {
  local queue; read_update
  queue=$(dirname "$(dirname "$ZIP")")/queue.json
  runuser -u lyra -- mkdir -p -m 700 "$(dirname "$ZIP")"
  as_code "$1" -m lyra backup "$ZIP"
  # La file d'attente n'est jamais dans une sauvegarde : à part, pour une annulation
  if [ -f "$queue" ]; then runuser -u lyra -- cp -p "$queue" "$ZIP.queue"; fi
}

switch_to() {
  read_update
  if [ "$OLD" != "$1" ]; then
    ln -sfn "$OLD" "$BASE/previous"
    echo "$ZIP" > "$SAVED"
  fi
  activate "$1"
}

finish_update() {
  local f; read_update
  rm -f "$RUNNING"
  for f in "$(dirname "$ZIP")"/avant-*; do
    case "$f" in "$(cat "$SAVED" 2>/dev/null)") ;; *) rm -f "$f" ;; esac
  done
}

# « lyra rollback » et ses données, comme avant cette mise à jour
pointers_back() {
  if [ -n "$PREV" ] && [ -d "$PREV" ]; then ln -sfn "$PREV" "$BASE/previous"; else rm -f "$BASE/previous"; fi
  if [ -n "$KEPT" ] && [ -f "$KEPT" ]; then echo "$KEPT" > "$SAVED"; else rm -f "$SAVED"; fi
}

# Remet la version d'avant, ses données et sa file d'attente. Faux si elle ne répond pas
cancel_update() {
  local new dir data=0; read_update
  new=$(target current)
  systemctl stop lyra || true
  if [ -f "$ZIP" ]; then
    for dir in "$new" "$OLD"; do
      if as_code "$dir" -c '
import sys
from lyra import backup, config
config.TMP_DIR.mkdir(parents=True, exist_ok=True)
backup.restore(sys.argv[1])
sys.exit(not backup.apply_waiting())' "$ZIP"; then data=1; break; fi
    done
    if [ $data = 1 ] && [ -f "$ZIP.queue" ]; then
      runuser -u lyra -- cp -p "$ZIP.queue" "$(dirname "$(dirname "$ZIP")")/queue.json" || data=0
    fi
    [ $data = 1 ] || say "Les données n'ont pas pu être remises comme avant : leur sauvegarde est $ZIP" \
      "The data could not be put back as it was: its backup is $ZIP" >&2
  fi
  activate "$OLD"
  CODE=$OLD                                  # ce programme vient peut-être du dossier effacé plus bas
  units >/dev/null 2>&1 || true
  if [ "$OLD" != "$new" ]; then
    version_of "$new" > "$REFUSED"           # la mise à jour automatique ne la remet pas
    rm -rf "$new"
  fi
  if [ $data = 1 ]; then rm -f "$ZIP" "$ZIP.queue"; fi
  pointers_back
  rm -f "$RUNNING"
  restart_lyra
}

# Abandonne avant le changement de version : seul le site est à relancer
abort_update() {
  read_update
  [ "$ZIP" = "$KEPT" ] || rm -f "$ZIP"
  rm -f "$ZIP.queue"
  pointers_back
  rm -f "$RUNNING"
  restart_lyra
}

# Une mise à jour a été coupée (courant, fenêtre fermée) : la finir si la nouvelle version
# marche, sinon revenir à celle d'avant
resume_update() {
  local now; read_update || OLD=
  say "La dernière mise à jour a été interrompue : reprise." "The last update was interrupted: resuming."
  now=$(target current)
  if [ "$now" = "$OLD" ]; then note failed ""; abort_update; return; fi
  if [ -n "$now" ]; then units >/dev/null 2>&1 || true; fi
  if ! [ -d "$OLD" ]; then                    # première installation : rien à quoi revenir
    if [ -n "$now" ] && restart_lyra; then rm -f "$RUNNING"; return 0; fi
    rm -f "$BASE/current" "$RUNNING"; return 1  # l'installation reprend au début
  fi
  if restart_lyra; then finish_update; note ok "$(version_of "$now")"; return 0; fi
  note refused "$(version_of "$now")"
  cancel_update
}
