#!/usr/bin/env bash
# Crée un conteneur Proxmox avec Lyrathek et Navidrome, ou met à jour un Lyrathek installé
# ainsi. À lancer en root sur le serveur Proxmox VE (8 ou plus récent) :
#
#   bash lyrathek-proxmox.sh                      installer
#   bash lyrathek-proxmox.sh update <numéro>      mettre à jour le conteneur
#
# Sans questions : LYRA_YES=1, et au besoin LYRA_CTID, LYRA_HOSTNAME, LYRA_STORAGE,
# LYRA_DISK et LYRA_MUSIC_DISK (Go), LYRA_RAM (Mo), LYRA_CORES, LYRA_BRIDGE, LYRA_VLAN,
# LYRA_IP (dhcp ou 192.0.2.10/24), LYRA_GATEWAY, LYRA_DNS, LYRA_WITH_NAVIDROME (1 ou 0).
# Musique déjà sur ce serveur (disque, NAS monté) : LYRA_MUSIC_FOLDER=/mnt/nas/musique.
# Rien n'y change : Lyrathek prend le numéro du compte à qui ce dossier appartient. S'il
# appartient à root, LYRA_MUSIC_CHOWN=1 le donne à Lyrathek avec tout son contenu.
# Les réglages de Lyrathek (LYRA_LANGUAGE, LYRA_NAVIDROME_USER, LYRA_NAVIDROME_PASSWORD…)
# sont transmis au conteneur : avec un compte, l'assistant n'est plus nécessaire.
# shellcheck disable=SC1111,SC2015,SC2086,SC2329
set -euo pipefail
umask 022                                    # pct create extrait le modèle avec ce masque
export LC_ALL=C.UTF-8 PERL_BADLANG=0

UI_LANG=${LYRA_LANGUAGE:-}
[ -n "$UI_LANG" ] || case "${LANG:-}" in fr*) UI_LANG=fr ;; esac
t() { if [ "$UI_LANG" = fr ]; then printf '%s' "$1"; else printf '%s' "$2"; fi; }
say() { printf '  %s\n' "$(t "$1" "$2")"; }
die() { printf '\n  ✗ %s\n' "$(t "$1" "$2")" >&2; exit 1; }

YES=${LYRA_YES:-0}
if [ "$YES" != 1 ] && [ "${1:-}" != update ] && ! { : </dev/tty; } 2>/dev/null; then
  die "Pas de clavier disponible : ajoute LYRA_YES=1 pour installer sans questions." \
    "No keyboard available: add LYRA_YES=1 to install without questions."
fi
ask() {                                      # ask VARIABLE "question" "question en"
  local answer
  printf '  %s [%s] : ' "$(t "$2" "$3")" "${!1}"
  read -r answer </dev/tty
  [ -z "$answer" ] || printf -v "$1" '%s' "$answer"
}

WORK=$(mktemp -d)
CREATED=
finish() {
  local rc=$?
  rm -rf "$WORK"
  if [ $rc != 0 ] && [ -n "$CREATED" ]; then
    printf '\n'
    say "L'installation s'est arrêtée. Le conteneur $CREATED est resté en place pour comprendre pourquoi." \
      "The installation stopped. Container $CREATED was left in place to find out why."
    say "Pour l'effacer et recommencer : pct stop $CREATED; pct destroy $CREATED" \
      "To delete it and start again: pct stop $CREATED; pct destroy $CREATED"
  fi
}
trap finish EXIT

# Le code de Lyrathek : LYRA_SOURCE (fichier ou adresse https), sinon celui joint à la
# fin de ce fichier par install/build.sh
fetch_code() {
  local out=$WORK/lyra.tar.gz line
  case "${LYRA_SOURCE:-}" in
    https://*) curl -fsSL --retry 3 -o "$out" "$LYRA_SOURCE" ;;
    ?*) cp "$LYRA_SOURCE" "$out" ;;
    *)
      line=$(grep -an -m1 '^__LYRA__$' "$0" 2>/dev/null | cut -d: -f1 || true)
      [ -n "$line" ] || die "Le code de Lyrathek n'est pas joint à ce fichier : utilise lyrathek-proxmox.sh, ou donne LYRA_SOURCE." \
        "Lyrathek's code is not attached to this file: use lyrathek-proxmox.sh, or set LYRA_SOURCE."
      tail -n "+$((line + 1))" "$0" | base64 -d > "$out" ;;
  esac
  gzip -t "$out" 2>/dev/null || die "Le fichier est incomplet : copie-le de nouveau." "The file is incomplete: copy it again."
}

inside() { pct exec "$CTID" -- env LC_ALL=C.UTF-8 PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin "$@"; }

[ "$(id -u)" = 0 ] || die "Lance cette commande en root." "Run this command as root."
command -v pct >/dev/null && command -v pveversion >/dev/null ||
  die "Ce script se lance sur le serveur Proxmox lui-même (menu du serveur, puis Shell)." \
    "This script runs on the Proxmox server itself (server menu, then Shell)."
ARCH=$(dpkg --print-architecture)
PVE=$(pveversion | sed -n 's|^pve-manager/\([0-9]*\).*|\1|p')
[ "${PVE:-0}" -ge 8 ] || die "Proxmox VE 8 ou plus récent est nécessaire." "Proxmox VE 8 or newer is required."

# --- Mise à jour ---------------------------------------------------------------------
if [ "${1:-}" = update ]; then
  CTID=${2:-}
  [[ $CTID =~ ^[0-9]+$ ]] && pct status "$CTID" >/dev/null 2>&1 ||
    die "Donne le numéro du conteneur de Lyrathek : update 120" "Give the number of Lyrathek's container: update 120"
  inside test -x /usr/local/bin/lyra || die "Lyrathek n'est pas dans le conteneur $CTID, ou il est arrêté." \
    "Lyrathek is not in container $CTID, or it is stopped."
  fetch_code
  pct push "$CTID" "$WORK/lyra.tar.gz" /root/lyra.tar.gz
  inside /usr/local/bin/lyra update /root/lyra.tar.gz
  inside rm -f /root/lyra.tar.gz
  exit 0
fi
[ $# = 0 ] || die "Commande inconnue : $1" "Unknown command: $1"

# --- Installation : réglages de départ -------------------------------------------------
fetch_code
printf '\n  ✦ Lyrathek\n\n'
if [ -z "$UI_LANG" ]; then
  UI_LANG=en
  if [ "$YES" != 1 ]; then
    CHOICE=1
    ask CHOICE "1 = English, 2 = Français" "1 = English, 2 = Français"
    case "$CHOICE" in 2|f*|F*) UI_LANG=fr ;; esac
  fi
fi

# Les emplacements qui acceptent un conteneur : nom et place libre (Kio)
stores() { pvesm status --content "$1" 2>/dev/null | awk 'NR > 1 && $3 == "active" {print $1, $6}'; }
pick_store() {                               # le premier des noms préférés, sinon le plus libre
  local list=$1 name; shift
  for name in "$@"; do
    if awk -v n="$name" '$1 == n {f = 1} END {exit !f}' <<<"$list"; then echo "$name"; return; fi
  done
  sort -k2 -n -r <<<"$list" | awk 'NR == 1 {print $1}'
}
ROOT_STORES=$(stores rootdir)
[ -n "$ROOT_STORES" ] || die "Aucun stockage n'accepte de conteneur. Active « Conteneur » dans Centre de données > Stockage." \
  "No storage accepts containers. Enable “Container” in Datacenter > Storage."
TPL_STORES=$(stores vztmpl)
[ -n "$TPL_STORES" ] || die "Aucun stockage n'accepte de modèle. Active « Modèle de conteneur » dans Centre de données > Stockage." \
  "No storage accepts templates. Enable “Container template” in Datacenter > Storage."
TPL_STORE=$(pick_store "$TPL_STORES" local)
BRIDGES=$(ip -o link show type bridge 2>/dev/null | awk -F': ' '{print $2}' | grep -v '^fwbr' || true)

CTID=${LYRA_CTID:-$(pvesh get /cluster/nextid)}
NAME=${LYRA_HOSTNAME:-lyrathek}
STORE=${LYRA_STORAGE:-$(pick_store "$ROOT_STORES" local-lvm local-zfs)}
DISK=${LYRA_DISK:-8}
MUSIC=${LYRA_MUSIC_DISK:-32}
FOLDER=${LYRA_MUSIC_FOLDER:-}
CHOWN=${LYRA_MUSIC_CHOWN:-0}
RAM=${LYRA_RAM:-1024}
CORES=${LYRA_CORES:-2}
BRIDGE=${LYRA_BRIDGE:-$(grep -x vmbr0 <<<"$BRIDGES" || head -n 1 <<<"$BRIDGES")}
VLAN=${LYRA_VLAN:-}
IP=${LYRA_IP:-dhcp}
GATEWAY=${LYRA_GATEWAY:-}
DNS=${LYRA_DNS:-}
WITH_ND=${LYRA_WITH_NAVIDROME:-1}

# --- Un dossier de musique du serveur -----------------------------------------------------
# Dans un conteneur non privilégié, le compte n du conteneur est le compte 100000 + n du
# serveur. Le compte lyra doit pourtant écrire comme le propriétaire du dossier :
#   propriétaire 100001 à 165535   lyra prend le numéro correspondant
#   autre compte, sauf root        une ligne lxc.idmap relie lyra à ce compte
#   root                           jamais relié : le dossier change de propriétaire, si on
#                                  l'accepte (sans le demander quand il est vide)
OWN=1500                                     # numéro de lyra quand rien ne l'impose
owner_ids() {                                # -> H_UID H_GID (serveur), C_UID C_GID (conteneur)
  H_UID=$(stat -c %u "$FOLDER"); H_GID=$(stat -c %g "$FOLDER")
  if root_owned; then H_UID=$((100000 + OWN)); H_GID=$H_UID; fi
  C_UID=$OWN; C_GID=$OWN
  if [ "$H_UID" -gt 100000 ] && [ "$H_UID" -le 165535 ]; then C_UID=$((H_UID - 100000)); fi
  if [ "$H_GID" = 0 ] || [ "$H_GID" = 100000 ]; then H_GID=$((100000 + OWN)); fi
  if [ "$H_GID" -gt 100000 ] && [ "$H_GID" -le 165535 ]; then C_GID=$((H_GID - 100000)); fi
}
root_owned() { case "$(stat -c %u "$FOLDER")" in 0|100000) ;; *) return 1 ;; esac; }
folder_empty() { [ -z "$(find "$FOLDER" -mindepth 1 -maxdepth 1 ! -name lost+found -print -quit)" ]; }
# Essai fait depuis le dossier : ses parents peuvent être fermés à ce compte
as_owner() { (cd "$FOLDER" && setpriv --reuid "$1" --regid "$2" --groups "$3" "${@:4}"); }
wrong_folder() {
  local real type nd=$((100000 + 999))
  [[ $FOLDER == /* && -d $FOLDER ]] ||
    { t "Le dossier $FOLDER n'existe pas sur ce serveur Proxmox. Branche le disque ou monte le NAS d'abord." \
      "The folder $FOLDER does not exist on this Proxmox server. Plug in the disk or mount the NAS first."; return; }
  real=$(readlink -f "$FOLDER")
  case "$real/" in
    /|/bin/*|/boot/*|/dev/*|/etc/*|/lib/*|/lib64/*|/proc/*|/root/*|/run/*|/sbin/*|/sys/*|/usr/*|/home/|/media/|/mnt/|/mnt/pve/|/opt/|/srv/|/tmp/|/var/|/var/lib/)
      t "$real est un dossier du système : choisis celui qui contient la musique." \
        "$real is a system folder: choose the one that holds the music."; return ;;
  esac
  [[ $real =~ ^[^[:space:],:=\"\\]+$ ]] ||
    { t "Le chemin du dossier ne doit contenir ni espace, ni virgule, ni guillemet." \
      "The folder's path must not contain spaces, commas or quotes."; return; }
  if root_owned; then
    type=$(stat -f -c %T "$FOLDER")
    case "$type" in
      cifs|smb|smb2|nfs|msdos|exfat|fuseblk|ntfs*|vfat)
        [ "$type" != nfs ] && t "Ce partage est monté au nom de root, Lyrathek ne pourrait pas y écrire. Remonte-le avec les options uid=$((100000 + OWN)),gid=$((100000 + OWN)), puis recommence." \
          "This share is mounted as root, so Lyrathek could not write to it. Remount it with the options uid=$((100000 + OWN)),gid=$((100000 + OWN)), then start again." ||
          t "Ce dossier NFS appartient à root. Sur le NAS, donne-le à un autre compte, puis recommence." \
            "This NFS folder belongs to root. On the NAS, give it to another account, then start again."
        return ;;
    esac
    [ "$CHOWN" = 1 ] || folder_empty ||
      { t "$real appartient à root : Lyrathek ne pourrait pas y écrire. Accepte de lui donner ce dossier (LYRA_MUSIC_CHOWN=1), ou choisis-en un autre." \
        "$real belongs to root: Lyrathek could not write to it. Agree to give it this folder (LYRA_MUSIC_CHOWN=1), or choose another one."; return; }
    return 0
  fi
  owner_ids
  as_owner "$H_UID" "$H_GID" "$H_GID" test -w . -a -x . ||
    { t "Le propriétaire de $real (compte $H_UID) n'a pas le droit d'y écrire : le disque ou le partage est peut-être en lecture seule." \
      "The owner of $real (account $H_UID) is not allowed to write to it: the disk or share may be read-only."; return; }
  if [ "$WITH_ND" = 1 ]; then
    as_owner "$nd" "$nd" "$H_GID" test -r . -a -x . ||
      { t "Navidrome ne pourrait pas lire $real : ouvre-le en lecture à son groupe (chmod g+rx)." \
        "Navidrome could not read $real: allow its group to read it (chmod g+rx)."; return; }
  fi
}
folder_note() {                              # ce qu'il faut savoir, sans bloquer
  local shut
  if root_owned; then
    folder_empty || say "Le dossier et tout son contenu changeront de propriétaire (root devient $((100000 + OWN))). Les fichiers eux-mêmes ne changent pas." \
      "The folder and everything in it will change owner (root becomes $((100000 + OWN))). The files themselves do not change."
    return 0
  fi
  # shellcheck disable=SC2016
  shut=$(as_owner "$H_UID" "$H_GID" "$H_GID" sh -c 'n=0; for d in */; do [ ! -d "$d" ] || [ -w "$d" ] || n=$((n + 1)); done; echo $n')
  [ "$shut" = 0 ] || say "Attention : $shut dossiers y appartiennent à un autre compte. Lyrathek les lira, sans pouvoir y ajouter de morceaux." \
    "Warning: $shut folders in it belong to another account. Lyrathek will read them but cannot add songs there."
}

summary() {
  local nd; nd=$(t "installé avec Lyrathek" "installed with Lyrathek")
  [ "$WITH_ND" = 1 ] || nd=$(t "le tien, ailleurs" "yours, elsewhere")
  cat <<S
  $(t "Conteneur" "Container")      $CTID ($NAME)
  $(t "Stockage " "Storage  ")      $STORE
  $(t "Musique  " "Music    ")      $([ -n "$FOLDER" ] && echo "$FOLDER" || t "$MUSIC Go dans le conteneur (m : un dossier du serveur)" "$MUSIC GB in the container (m: a folder of the server)")
  $(t "Système  " "System   ")      $DISK $(t "Go" "GB"), $RAM $(t "Mo de mémoire" "MB of memory"), $CORES $(t "cœurs" "cores")
  $(t "Réseau   " "Network  ")      $BRIDGE${VLAN:+, VLAN $VLAN}, $([ "$IP" = dhcp ] && t "adresse automatique" "automatic address" || echo "$IP")${GATEWAY:+, $(t "passerelle" "gateway") $GATEWAY}
  Navidrome      $nd

S
}

# Vide si tout va bien, sinon ce qu'il faut corriger
wrong() {
  local ipre='^([0-9]{1,3}\.){3}[0-9]{1,3}' free n
  [[ $CTID =~ ^[1-9][0-9]{2,8}$ ]] && pvesh get /cluster/nextid --vmid "$CTID" >/dev/null 2>&1 ||
    { t "Le numéro $CTID est déjà pris ou n'est pas valide." "Number $CTID is already used or not valid."; return; }
  [[ $NAME =~ ^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$ ]] ||
    { t "Le nom ne peut contenir que des lettres, des chiffres et des tirets." "The name can only contain letters, digits and hyphens."; return; }
  for n in "$DISK" "$MUSIC" "$RAM" "$CORES"; do
    [[ $n =~ ^[1-9][0-9]{0,6}$ ]] || { t "« $n » n'est pas un nombre entier." "“$n” is not a whole number."; return; }
  done
  [ "$DISK" -ge 5 ] || { t "Le système a besoin de 5 Go au moins." "The system needs at least 5 GB."; return; }
  [ "$RAM" -ge 1024 ] || { t "Lyrathek a besoin de 1024 Mo de mémoire au moins." "Lyrathek needs at least 1024 MB of memory."; return; }
  free=$(awk -v n="$STORE" '$1 == n {print int($2 / 1048576)}' <<<"$ROOT_STORES")
  [ -n "$free" ] || { t "Le stockage $STORE n'existe pas ou n'accepte pas de conteneur. Possibles : $(awk '{print $1}' <<<"$ROOT_STORES" | xargs)." \
    "Storage $STORE does not exist or does not accept containers. Possible: $(awk '{print $1}' <<<"$ROOT_STORES" | xargs)."; return; }
  if [ -n "$FOLDER" ]; then
    [ "$DISK" -le "$free" ] || { t "Il reste $free Go sur $STORE, il en faut $DISK." "$STORE has $free GB left, $DISK are needed."; return; }
    n=$(wrong_folder); [ -z "$n" ] || { echo "$n"; return; }
  elif [ $((DISK + MUSIC)) -gt "$free" ]; then t "Il reste $free Go sur $STORE, il en faut $((DISK + MUSIC)). Baisse la place pour la musique ou change de stockage." \
    "$STORE has $free GB left, $((DISK + MUSIC)) are needed. Lower the space for music or change storage."; return
  fi
  [ -n "$BRIDGE" ] && ip link show "$BRIDGE" >/dev/null 2>&1 ||
    { t "Le réseau « $BRIDGE » n'existe pas. Possibles : $(xargs <<<"$BRIDGES")." "Network “$BRIDGE” does not exist. Possible: $(xargs <<<"$BRIDGES")."; return; }
  [[ $VLAN =~ ^[0-9]{0,4}$ ]] || { t "Le VLAN doit être un nombre." "The VLAN must be a number."; return; }
  if [ "$IP" != dhcp ]; then
    [[ $IP =~ $ipre/[0-9]{1,2}$ ]] || { t "L'adresse doit ressembler à 192.0.2.10/24, ou dhcp." "The address must look like 192.0.2.10/24, or dhcp."; return; }
    [[ $GATEWAY =~ $ipre$ ]] || { t "Avec une adresse fixe, donne aussi la passerelle (l'adresse de ta box)." \
      "With a fixed address, also give the gateway (your router's address)."; return; }
  fi
  [[ -z $DNS || $DNS =~ $ipre( |$) ]] || { t "Le DNS doit être une adresse IP." "The DNS must be an IP address."; return; }
}

change() {
  say "Entrée garde la valeur entre crochets." "Enter keeps the value in brackets."
  ask CTID "Numéro du conteneur" "Container number"
  ask NAME "Nom" "Name"
  ask STORE "Stockage ($(awk '{print $1}' <<<"$ROOT_STORES" | xargs))" "Storage ($(awk '{print $1}' <<<"$ROOT_STORES" | xargs))"
  ask FOLDER "Dossier de musique déjà sur ce serveur ou sur un NAS monté (- = aucun)" "Music folder already on this server or a mounted NAS (- = none)"
  [ "$FOLDER" != - ] || FOLDER=
  [ -n "$FOLDER" ] || ask MUSIC "Place pour la musique, en Go (10 Go = environ 2000 morceaux)" "Space for music, in GB (10 GB = about 2000 songs)"
  ask RAM "Mémoire, en Mo" "Memory, in MB"
  ask CORES "Cœurs de processeur" "Processor cores"
  ask BRIDGE "Réseau ($(xargs <<<"$BRIDGES"))" "Network ($(xargs <<<"$BRIDGES"))"
  ask VLAN "VLAN (vide si tu ne sais pas)" "VLAN (empty if unsure)"
  ask IP "Adresse : dhcp, ou par exemple 192.0.2.10/24" "Address: dhcp, or for example 192.0.2.10/24"
  if [ "$IP" = dhcp ]; then GATEWAY=; else ask GATEWAY "Passerelle (l'adresse de ta box)" "Gateway (your router's address)"; fi
  ask DNS "Serveur DNS (vide = celui de Proxmox)" "DNS server (empty = Proxmox's)"
  ask WITH_ND "Installer Navidrome avec Lyrathek : 1 = oui, 0 = j'en ai déjà un" "Install Navidrome with Lyrathek: 1 = yes, 0 = I already have one"
  if [ -n "$FOLDER" ] && [ -d "$FOLDER" ] && root_owned && ! folder_empty; then
    say "$FOLDER appartient à root. Pour y écrire, Lyrathek doit en devenir propriétaire, avec tout son contenu." \
      "$FOLDER belongs to root. To write to it, Lyrathek must become its owner, with everything in it."
    CHOWN=0; ask CHOWN "Donner ce dossier à Lyrathek : 1 = oui, 0 = non" "Give this folder to Lyrathek: 1 = yes, 0 = no"
  fi
  printf '\n'
}

while :; do
  summary
  BAD=$(wrong)
  if [ "$YES" = 1 ]; then
    [ -z "$BAD" ] || die "$BAD" "$BAD"
    break
  fi
  if [ -n "$BAD" ]; then printf '  ✗ %s\n\n' "$BAD"; change; continue; fi
  [ -z "$FOLDER" ] || { owner_ids; folder_note; }
  CHOICE=
  printf '  %s ' "$(t "Entrée = installer, m = modifier, q = quitter :" "Enter = install, m = change, q = quit:")"
  read -r CHOICE </dev/tty
  case "$CHOICE" in q|Q) exit 0 ;; m|M) printf '\n'; change ;; '') break ;; esac
done
[ -z "$FOLDER" ] || owner_ids

# --- Création --------------------------------------------------------------------------
LOG=/var/log/lyra-proxmox-$CTID.log
: > "$LOG"; chmod 600 "$LOG"
step() {
  local text; text=$(t "$1" "$2"); shift 2
  printf '  … %s' "$text"
  if "$@" >>"$LOG" 2>&1; then printf '\r  ✓ %s\n' "$text"; return 0; fi
  printf '\r  ✗ %s\n\n' "$text"; tail -n 10 "$LOG" | sed 's/^/    /'
  printf '\n'; say "Détail complet : $LOG" "Full log: $LOG"
  exit 1
}

# Debian 13 demande un Proxmox 9 : la 12 convient aux deux
DEBIAN=13; [ "$PVE" -ge 9 ] || DEBIAN=12
template() {
  pveam update || true                       # sans réseau, un modèle déjà là suffit
  TEMPLATE=$({ pveam available --section system | awk '{print $2}'
    pveam list "$TPL_STORE" | awk 'NR > 1 {sub(/.*vztmpl\//, "", $1); print $1}'; } |
    grep -E "^debian-$DEBIAN-standard_.*_$ARCH\.tar\." | sort -V | tail -n 1)
  [ -n "$TEMPLATE" ] || { echo "Aucun modèle Debian $DEBIAN pour $ARCH."; return 1; }
  # Pas de « grep -q » après pveam : il le couperait en pleine écriture
  case "$(pveam list "$TPL_STORE")" in *"/$TEMPLATE "*) ;; *) pveam download "$TPL_STORE" "$TEMPLATE" ;; esac
}
create() {
  local net="name=eth0,bridge=$BRIDGE,ip=$IP${GATEWAY:+,gw=$GATEWAY}${VLAN:+,tag=$VLAN}" mp=()
  [ -n "$FOLDER" ] || mp=(--mp0 "$STORE:$MUSIC,mp=/music,backup=1")
  pct create "$CTID" "$TPL_STORE:vztmpl/$TEMPLATE" --hostname "$NAME" --ostype debian --arch "$ARCH" \
    --unprivileged 1 --features nesting=1 --cores "$CORES" --memory "$RAM" --swap 512 \
    --rootfs "$STORE:$DISK" "${mp[@]}" --net0 "$net" \
    ${DNS:+--nameserver "$DNS"} --timezone host --onboot 1 --tags lyrathek || return 1
  CREATED=$CTID
  [ -z "$FOLDER" ] || share_folder || return 1
  pct start "$CTID"
}
share_folder() {
  FOLDER=$(readlink -f "$FOLDER")
  if root_owned; then
    if folder_empty; then chown "$H_UID:$H_GID" "$FOLDER"; else chown -R -h --from="$(stat -c %u "$FOLDER")" "$H_UID:$H_GID" "$FOLDER"; fi || return 1
  fi
  pct set "$CTID" --mp0 "$FOLDER,mp=/music" || return 1
  [ "$H_UID" != $((100000 + C_UID)) ] || [ "$H_GID" != $((100000 + C_GID)) ] || return 0
  # /etc/subuid et /etc/subgid autorisent root à relier ces comptes à un conteneur
  allow /etc/subuid "$H_UID" && allow /etc/subgid "$H_GID" || return 1
  { idmap u "$C_UID" "$H_UID"; idmap g "$C_GID" "$H_GID"; } >> "/etc/pve/lxc/$CTID.conf"
}
allow() {
  awk -F: -v n="$2" '$1 == "root" && n >= $2 && n < $2 + $3 {f = 1} END {exit !f}' "$1" || echo "root:$2:1" >> "$1"
}
idmap() {                                    # tout est décalé de 100000, sauf un compte
  if [ "$3" = $((100000 + $2)) ]; then echo "lxc.idmap: $1 0 100000 65536"; return; fi
  printf 'lxc.idmap: %s\n' "$1 0 100000 $2" "$1 $2 $3 1" "$1 $(($2 + 1)) $((100001 + $2)) $((65535 - $2))"
}
online() {
  for _ in $(seq 45); do
    if inside getent ahosts deb.debian.org; then return 0; fi
    sleep 2
  done
  echo "Le conteneur n'a pas accès à Internet : vérifie le réseau $BRIDGE, l'adresse et le DNS."
  echo "The container has no Internet access: check network $BRIDGE, the address and the DNS."
  return 1
}
upgrade() { inside env DEBIAN_FRONTEND=noninteractive sh -c 'apt-get update && apt-get -y upgrade'; }
send() {
  # Tout réglage LYRA_* de Lyrathek va au conteneur dans un fichier : un mot de passe ne
  # doit pas apparaître dans la liste des programmes
  local v
  (umask 077
    for v in $(compgen -e | grep '^LYRA_' | grep -Ev '^LYRA_(YES|SOURCE|CTID|HOSTNAME|STORAGE|DISK|MUSIC_DISK|MUSIC_FOLDER|MUSIC_CHOWN|UID|GID|RAM|CORES|BRIDGE|VLAN|IP|GATEWAY|DNS|WITH_NAVIDROME|LANGUAGE)$' || true); do
      printf '%s=%q\n' "$v" "${!v}"
    done > "$WORK/answers"
    printf 'LYRA_LANGUAGE=%s\nLYRA_WITH_NAVIDROME=%s\n' "$UI_LANG" "$WITH_ND" >> "$WORK/answers"
    [ -z "$FOLDER" ] || printf 'LYRA_UID=%s\nLYRA_GID=%s\n' "$C_UID" "$C_GID" >> "$WORK/answers")
  pct push "$CTID" "$WORK/answers" /root/lyra-answers --perms 600 &&
    pct push "$CTID" "$WORK/lyra.tar.gz" /root/lyra.tar.gz &&
    inside sh -c 'rm -rf /root/lyra && tar -C /root --no-same-owner -xzf /root/lyra.tar.gz'
}

printf '\n'
step "Modèle Debian $DEBIAN" "Debian $DEBIAN template" template
step "Création du conteneur $CTID" "Creating container $CTID" create
step "Connexion à Internet" "Internet connection" online
step "Mises à jour de Debian" "Debian updates" upgrade
step "Envoi de Lyrathek" "Sending Lyrathek" send
printf '\n'
RC=0
inside env LYRA_ANSWERS=/root/lyra-answers bash /root/lyra/install/install.sh || RC=$?
inside rm -rf /root/lyra /root/lyra.tar.gz /root/lyra-answers || true
[ $RC = 0 ] || exit 1
CREATED=

LINK=$(inside /usr/local/bin/lyra link | tail -n 1 | sed 's/^ *//')
SITE=${LINK%%\?*}; SITE=${SITE##*: }
pct set "$CTID" --description "$(printf '# Lyrathek\n\n%s\n\n%s' "$SITE" \
  "$(t "Commandes, dans la console du conteneur : \`lyra status\`, \`lyra link\`, \`lyra backup\`, \`lyra help\`." \
    "Commands, in the container's console: \`lyra status\`, \`lyra link\`, \`lyra backup\`, \`lyra help\`.")")" >>"$LOG" 2>&1 || true

printf '\n'
case "$LINK" in
  http*) say "Ouvre cette adresse dans ton navigateur pour terminer :" "Open this address in your browser to finish:"
    printf '\n    %s\n\n' "$LINK"
    say "Elle contient un code : ne la partage pas. Pour la revoir : pct exec $CTID -- lyra link" \
      "It contains a code: do not share it. To see it again: pct exec $CTID -- lyra link" ;;
  *) printf '  %s\n' "$LINK" ;;
esac
if [ -n "$FOLDER" ]; then
  say "Les sauvegardes de Proxmox ne contiennent pas $FOLDER : garde une copie de ta musique ailleurs." \
    "Proxmox backups do not include $FOLDER: keep a copy of your music elsewhere."
else say "Agrandir la place pour la musique : pct resize $CTID mp0 +10G" "To add space for music: pct resize $CTID mp0 +10G"
fi
exit 0
