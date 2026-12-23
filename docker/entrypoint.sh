#!/usr/bin/env bash
# Démarre Lyrathek dans son conteneur, avec le compte PUID:PGID (1000:1000 par défaut).
#   prepare   donne les dossiers à ce compte, puis s'arrête (voir compose.yaml)
set -euo pipefail
umask 022
uid=${PUID:-1000} gid=${PGID:-1000}
[[ $uid =~ ^[1-9][0-9]*$ && $gid =~ ^[1-9][0-9]*$ ]] ||
  { echo "PUID et PGID doivent être des nombres, et pas 0 (root)." >&2; exit 1; }

# Le dossier lui-même, jamais ce qu'il contient : une bibliothèque déjà là ne change pas
own() {
  local dir
  for dir; do
    mkdir -p "$dir"
    [ "$(stat -c %u "$dir")" != 0 ] || chown "$uid:$gid" "$dir"
  done
}

if [ "${1:-}" = prepare ]; then
  own /data /data/lyra /data/navidrome /music
  exit 0
fi

run=()
if [ "$(id -u)" = 0 ]; then
  own /data /data/lyra /music
  run=(setpriv --reuid "$uid" --regid "$gid" --clear-groups --no-new-privs --inh-caps=-all --bounding-set=-all)
  # yt-dlp change souvent : à jour au démarrage, puis chaque jour, sans attendre une image
  if [ "${LYRA_YTDLP_UPDATE:-1}" = 1 ]; then
    (while :; do
      setpriv --reuid lyra-ytdlp --clear-groups --no-new-privs --inh-caps=-all --bounding-set=-all \
        env HOME=/tmp PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
        bash /opt/lyra/current/install/update-ytdlp || true
      sleep 1d
    done) &
  fi
else
  echo "Lancé sans root : yt-dlp ne se mettra à jour qu'avec l'image."
fi
export HOME=/tmp
python=/opt/lyra/current/venv/bin/python

# Nouvelle version de Lyrathek : les données sont d'abord sauvegardées
version=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' lyra/__init__.py)
mark=$LYRA_DATA_DIR/version
if [ -f "$mark" ] && [ "$(cat "$mark")" != "$version" ]; then
  echo "Mise à jour $(cat "$mark") -> $version : sauvegarde des données"
  "${run[@]}" "$python" -m lyra backup
fi
"${run[@]}" sh -c 'mkdir -p "${1%/*}" && printf "%s\n" "$2" > "$1"' _ "$mark" "$version" ||
  { echo "Lyrathek ne peut pas écrire dans /data : donne ce dossier au compte $uid:$gid." >&2; exit 1; }

exec "${run[@]}" "$python" -m lyra "$@"
