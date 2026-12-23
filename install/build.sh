#!/usr/bin/env bash
# Fabrique, depuis le dernier commit :
#   lyra-<version>.tar.gz   le code, pour « lyra update »
#   lyrathek-proxmox.sh         install/proxmox.sh avec ce code joint : un seul fichier à lancer
set -euo pipefail
cd "$(dirname "$0")/.."
out=${1:-dist}; mkdir -p "$out"
version=$(git show HEAD:lyra/__init__.py | sed -n 's/^__version__ = "\(.*\)"/\1/p')
tar=$out/lyrathek-$version.tar.gz
git archive --format=tar --prefix=lyra/ HEAD | gzip -9n > "$tar"
{ git show HEAD:install/proxmox.sh; echo __LYRA__; base64 "$tar"; } > "$out/lyrathek-proxmox.sh"
chmod +x "$out/lyrathek-proxmox.sh"
ls -l "$out"
