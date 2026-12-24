# Fonctions communes à install.sh et à la commande lyra.
# shellcheck shell=bash disable=SC2034,SC1111
RELEASES=${LYRA_RELEASES:-https://github.com/nolhanjarrige-ctrl/Lyrathek/releases}
BASE=/opt/lyra
DATA=/var/lib/lyra
ENV_FILE=/etc/lyra/lyra.env
ND_TOML=/etc/navidrome/navidrome.toml
UPDATES=$BASE/update.json                   # résultat de la dernière mise à jour, lu par le site
REFUSED=$BASE/version-refusee               # version revenue en arrière : plus jamais d'office
ND_MARK=/etc/lyra/navidrome-inclus          # ce Navidrome a été installé par Lyrathek

setting() {
  local v; v=$(sed -n "s/^$1=//p" "$ENV_FILE" 2>/dev/null | tail -n 1)
  case "$v" in \"*\") v=${v#\"}; v=${v%\"} ;; esac
  printf '%s' "$v"
}

UI_LANG=${LYRA_LANGUAGE:-$(setting LYRA_LANGUAGE)}
[ -n "$UI_LANG" ] || case "${LC_ALL:-${LANG:-}}" in fr*) UI_LANG=fr ;; *) UI_LANG=en ;; esac
t() { if [ "$UI_LANG" = fr ]; then printf '%s' "$1"; else printf '%s' "$2"; fi; }
say() { printf '  %s\n' "$(t "$1" "$2")"; }
die() { printf '\n  ✗ %s\n' "$(t "$1" "$2")" >&2; exit 1; }

# python -m lyra …, avec le compte et les réglages du service
as_lyra() {
  (cd "$BASE/current" && runuser -u lyra -- env LYRA_MUSIC_DIR=/music LYRA_YTDLP="$BASE/yt-dlp/bin/yt-dlp" \
    "$BASE/current/venv/bin/python" -m lyra "$@")
}

port() { local p; p=$(setting LYRA_PORT); echo "${p:-8095}"; }

# Le site répond-il ? (secondes d'attente au plus ; inutile s'il s'arrête sans cesse)
site_up() {
  local end=$((SECONDS + ${1:-60}))
  while [ $SECONDS -lt $end ]; do
    case "$(curl -s -m 8 "http://127.0.0.1:$(port)/api/status")" in *'"status"'*) return 0 ;; esac
    [ "$(systemctl show lyra -p NRestarts --value)" -lt 3 ] || return 1
    sleep 1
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

# Change la version active, d'un coup
activate() { ln -sfn "$1" "$BASE/.next" && mv -T "$BASE/.next" "$BASE/current"; }
