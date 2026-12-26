#!/bin/sh
# Met à jour le conteneur de Lyrathek (voir compose.maj-auto.yaml). Chaque nuit si le réglage
# LYRA_AUTO_UPDATE est actif, ou dès que l'administrateur le demande dans le site.
# L'image reste celle de compose.yaml. Si la nouvelle ne répond pas, l'ancienne revient.
set -u
ASK=/data/update-request
CUT=/maj/en-cours                            # mise à jour commencée : images, version, annulée ?
NIGHT=04                                     # heure du conteneur de Lyrathek (réglage TZ)

label() { docker inspect -f "{{index .Config.Labels \"com.docker.compose.$2\"}}" "$1"; }
version() { docker image inspect -f '{{index .Config.Labels "org.opencontainers.image.version"}}' "$1" 2>/dev/null; }
site() {                                     # site [-a] : même arrêté
  docker ps -q --filter "label=com.docker.compose.project=$PROJECT" \
    --filter label=com.docker.compose.service=lyra --filter label=com.docker.compose.oneoff=False "$@" | head -n 1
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
import urllib.error as e, urllib.request as r
from lyra import config
host = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(config.BIND, config.BIND)
host = f"[{host}]" if ":" in host else host
get = r.build_opener(r.ProxyHandler({})).open
try: body = get(f"http://{host}:{config.PORT}/api/status", timeout=8).read()
except e.HTTPError as x: body = x.read()
assert b"\"status\"" in body' 2>/dev/null; then return 0; fi
    sleep 3
  done
  return 1
}

# Une commande dans les données, sans réseau, avec le compte à qui elles sont : jamais root
in_data() {
  docker run --rm -i --network none --volumes-from "$ME" --user "$(stat -c %u:%g /data/lyra)" \
    --workdir /data/lyra --entrypoint sh "$(docker inspect -f '{{.Config.Image}}' "$ME")" -euc "$1"
}
KEEP="./backups ./tmp ./trash ./previews"    # ce qu'une nouvelle version ne transforme pas

# Copie exacte des données, site arrêté : rien ne change entre la copie et la nouvelle version
save_data() {
  skip=
  for d in $KEEP; do skip="$skip --exclude $d"; done
  in_data "tar -c -f - $skip ." > /maj/donnees.tar && [ -s /maj/donnees.tar ]
}

# Tout est d'abord déplié à côté : un disque plein ne change rien aux données en place
put_data_back() {
  in_data "
    rm -rf ./tmp/retour; mkdir -p ./tmp/retour; tar -x -f - -C ./tmp/retour
    for f in ./* ./.[!.]*; do
      case \" $KEEP \" in *\" \$f \"*) ;; *) rm -rf \"\$f\" ;; esac
    done
    for f in ./tmp/retour/* ./tmp/retour/.[!.]*; do [ ! -e \"\$f\" ] || mv \"\$f\" .; done
    rm -rf ./tmp/retour" < /maj/donnees.tar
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
  rm -f /maj/donnees.tar
  printf '%s\n' "$old" "$new" "$ref" "$v" non > "$CUT.new"; mv "$CUT.new" "$CUT"
  finish
}

# La suite d'une mise à jour, aussi après une coupure : tout ce qu'il faut savoir est dans CUT
finish() {
  { read -r old; read -r new; read -r ref; read -r v; read -r cancelled; } < "$CUT" || { rm -f "$CUT"; return; }
  c=$(site -a)
  if [ "$cancelled" = non ] && [ "$(docker inspect -f '{{.Image}}' "$c" 2>/dev/null)" != "$new" ]; then
    docker stop "$c" >/dev/null
    if ! save_data; then
      echo "Les données n'ont pas pu être copiées : rien n'est changé."
      docker tag "$old" "$ref"; docker start "$c" >/dev/null
      rm -f "$CUT" /maj/donnees.tar; note failed "$v"; return
    fi
  fi
  if [ "$cancelled" = non ] && compose lyra && answers "$new"; then
    # On garde l'image d'avant, pas les précédentes
    last=$(cat /maj/previous 2>/dev/null); echo "$old" > /maj/previous
    if [ -n "$last" ] && [ "$last" != "$old" ]; then docker rmi "$last" >/dev/null 2>&1; fi
    rm -f "$CUT" /maj/donnees.tar; note ok "$v"; return
  fi
  echo "La nouvelle version ne répond pas : retour à la précédente."
  docker tag "$old" "$ref"
  c=$(site -a); result=failed
  if [ -z "$c" ] || [ "$(docker inspect -f '{{.Image}}' "$c")" != "$old" ]; then
    echo "$new" > /maj/refused; result=refused
    # Coupée d'ici à la fin : ne surtout pas relancer la nouvelle version sur des données à moitié remises
    printf '%s\n' "$old" "$new" "$ref" "$v" oui > "$CUT.new"; mv "$CUT.new" "$CUT"
    [ -z "$c" ] || docker stop "$c" >/dev/null
    # Plus de copie : elle avait déjà été remise avant la coupure
    if [ ! -f /maj/donnees.tar ] || put_data_back; then rm -f /maj/donnees.tar
    else echo "Les données n'ont pas pu être remises comme avant : leur copie reste dans /maj/donnees.tar"; result=failed; fi
  fi
  compose lyra || docker start "$c" >/dev/null
  answers "$old" || echo "Lyrathek ne répond plus : docker compose logs lyra"
  rm -f "$CUT"; note $result "$v"
}

# Le réglage, lu par Lyrathek lui-même : variable, fichier, guillemets…
wanted() {
  docker exec "$1" /opt/lyra/current/venv/bin/python -c '
import sys
from lyra import config
sys.exit(not config.AUTO_UPDATE)' 2>/dev/null
}

ME=$(hostname)
PROJECT=$(label "$ME" project) || exit 1
[ -f /maj/update.json ] || { echo null > /maj/update.json; }
if [ -f "$CUT" ]; then finish; fi
done_day="" tick=0
while :; do
  if [ -e "$ASK" ] || [ -L "$ASK" ]; then rm -rf "$ASK"; update asked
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
