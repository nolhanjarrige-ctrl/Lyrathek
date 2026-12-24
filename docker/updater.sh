#!/bin/sh
# Met à jour le conteneur de Lyrathek (voir compose.maj-auto.yaml). Chaque nuit si le réglage
# LYRA_AUTO_UPDATE est actif, ou dès que l'administrateur le demande dans le site.
# L'image reste celle de compose.yaml. Si la nouvelle ne répond pas, l'ancienne revient.
set -u
ASK=/data/update-request
NIGHT=04                                     # heure du conteneur de Lyrathek (réglage TZ)

label() { docker inspect -f "{{index .Config.Labels \"com.docker.compose.$2\"}}" "$1"; }
version() { docker image inspect -f '{{index .Config.Labels "org.opencontainers.image.version"}}' "$1" 2>/dev/null; }
site() {
  docker ps -q --filter "label=com.docker.compose.project=$PROJECT" \
    --filter label=com.docker.compose.service=lyra --filter label=com.docker.compose.oneoff=False | head -n 1
}

# note résultat version : pour l'onglet Admin
note() {
  echo "$(date '+%F %T') $1 $2"
  printf '{"ts": %s, "result": "%s", "version": "%s"}\n' "$(date +%s)" "$1" "$2" > /maj/.new
  mv /maj/.new /maj/update.json
}

# compose arguments… : avec les fichiers et le dossier de la commande d'origine
compose() {
  dir=$(label "$ME" project.working_dir)
  files=$(label "$ME" project.config_files)
  envs=$(label "$ME" project.environment_file)
  set -- up -d --no-build "$@"
  old_ifs=$IFS; IFS=,
  for f in $envs; do set -- --env-file "$f" "$@"; done
  n=0; for f in $files; do n=$((n + 1)); done
  while [ $n -gt 0 ]; do                     # le dernier fichier passe devant : garder l'ordre
    i=0; for f in $files; do i=$((i + 1)); [ $i != $n ] || set -- -f "$f" "$@"; done
    n=$((n - 1))
  done
  IFS=$old_ifs
  docker run --rm --network none -v /var/run/docker.sock:/var/run/docker.sock -v "$dir:$dir:ro" -w "$dir" \
    "$(docker inspect -f '{{.Config.Image}}' "$ME")" docker compose -p "$PROJECT" --project-directory "$dir" "$@"
}

# Le site répond-il, avec cette image ? (Navidrome arrêté : ce n'est pas la faute de la version)
answers() {
  end=$(($(date +%s) + 180))
  while [ "$(date +%s)" -lt $end ]; do
    c=$(site)
    if [ -n "$c" ] && [ "$(docker inspect -f '{{.Image}}' "$c")" = "$1" ] &&
      docker exec "$c" /opt/lyra/current/venv/bin/python -c '
import os, urllib.error as e, urllib.request as r
url = "http://127.0.0.1:%s/api/status" % (os.environ.get("LYRA_PORT") or 8095)
try: body = r.urlopen(url, timeout=8).read()
except e.HTTPError as x: body = x.read()
assert b"\"status\"" in body' 2>/dev/null; then return 0; fi
    sleep 3
  done
  return 1
}

update() {
  c=$(site); [ -n "$c" ] || { note failed ""; return; }
  ref=$(docker inspect -f '{{.Config.Image}}' "$c")
  old=$(docker inspect -f '{{.Image}}' "$c")
  now=$(version "$old")
  [ -n "$now" ] || { note local ""; return; }  # image construite sur ce serveur : ne pas l'écraser
  docker pull -q "$ref" >/dev/null || { note unreachable ""; return; }
  new=$(docker image inspect -f '{{.Id}}' "$ref")
  v=$(version "$new")
  if [ "$new" = "$old" ]; then note same "$now"; return; fi
  if [ "$1" = night ] && [ "$new" = "$(cat /maj/refused 2>/dev/null)" ]; then docker tag "$old" "$ref"; return; fi
  note running "$v"
  saved=$(docker exec "$c" lyra backup) || { docker tag "$old" "$ref"; note failed "$v"; return; }
  if compose lyra && answers "$new"; then
    # On garde l'image d'avant, pas les précédentes
    last=$(cat /maj/previous 2>/dev/null); echo "$old" > /maj/previous
    if [ -n "$last" ] && [ "$last" != "$old" ]; then docker rmi "$last" >/dev/null 2>&1; fi
    note ok "$v"; return
  fi
  echo "La nouvelle version ne répond pas : retour à la précédente."
  docker tag "$old" "$ref"
  c=$(site)
  if [ -n "$c" ] && [ "$(docker inspect -f '{{.Image}}' "$c")" = "$old" ]; then note failed "$v"; return; fi
  echo "$new" > /maj/refused
  compose lyra && answers "$old" && c=$(site) &&
    docker exec "$c" lyra restore "$saved" && docker restart "$c" >/dev/null
  note refused "$v"
}

wanted() {
  v=$(docker exec "$1" printenv LYRA_AUTO_UPDATE 2>/dev/null)
  [ -n "$v" ] || v=$(sed -n 's/^LYRA_AUTO_UPDATE=//p' /data/lyra.env 2>/dev/null | tail -n 1 | tr -d "\"'")
  case "$(echo "$v" | tr '[:upper:]' '[:lower:]')" in ''|0|no|non|false|off) return 1 ;; esac
}

ME=$(hostname)
PROJECT=$(label "$ME" project) || exit 1
[ -f /maj/update.json ] || { echo null > /maj/update.json; }
done_day="" tick=0
while :; do
  if [ -e "$ASK" ] || [ -L "$ASK" ]; then rm -f "$ASK"; update asked
  elif [ $((tick % 60)) = 0 ]; then
    c=$(site)
    if [ -n "$c" ] && now=$(docker exec "$c" date '+%F %H' 2>/dev/null) &&
      [ "${now#* }" = "$NIGHT" ] && [ "${now% *}" != "$done_day" ]; then
      done_day=${now% *}
      if wanted "$c"; then update night; fi
    fi
  fi
  tick=$((tick + 1)); sleep 10
done
