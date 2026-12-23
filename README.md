# Lyrathek

Demander, ranger et écouter sa musique, chez soi, avec [Navidrome](https://www.navidrome.org/).

> En construction : Lyrathek fonctionne et se règle dans le navigateur, en français et en anglais.
> Il s'installe sur Proxmox avec un script, ou partout ailleurs avec Docker.

On écrit un titre, on colle un lien ou on fait écouter un son. Lyrathek identifie le morceau, le
télécharge, écrit ses tags et sa pochette, le range dans `Artiste/Album/` et prévient Navidrome.
Quand Lyrathek n'est pas sûr, il demande : rien n'entre dans la bibliothèque sans accord.

Chaque compte choisit sa langue et sa présentation : le mode simple ne montre que Demander, Mes
ajouts et Écouter. On peut aussi envoyer ses propres fichiers (MP3, M4A, FLAC, OGG, OPUS).

## Téléchargements

Ils sont coupés au départ. L'administrateur lit un avertissement puis les active lui-même, pendant
l'installation ou dans l'onglet Admin. Sans eux, Lyrathek range les fichiers envoyés et garde les
comptes, les playlists et l'écoute.

Lyrathek est prévu pour un usage personnel. Vous êtes responsable de ce que vous téléchargez. Lyrathek va
lentement exprès : 20 morceaux seuls par heure et par compte, 100 par heure en tout, et des pauses
de 5 à 15 minutes dans les gros lots. Un morceau seul passe avant un gros lot.

## Installer sur Proxmox

Il faut Proxmox VE 8 ou plus récent. Copier `lyrathek-proxmox.sh` sur le serveur, puis dans son Shell,
en root :

```sh
bash lyrathek-proxmox.sh
```

Le script montre ce qu'il va créer (un conteneur Debian non privilégié, avec Lyrathek et Navidrome),
puis donne l'adresse à ouvrir dans le navigateur. Rien n'est créé avant la touche Entrée. La musique
a son propre volume, `/music`, que les mises à jour ne touchent jamais.

`install/build.sh` fabrique ce fichier. Pour installer sans questions, voir l'en-tête de
[install/proxmox.sh](install/proxmox.sh). Sur un serveur Debian sans Proxmox, lancer en root
`bash install/install.sh` depuis le dossier du code.

### Utiliser une musique et un Navidrome déjà là

**La musique est dans un dossier du serveur Proxmox** (disque branché, NAS déjà monté) : répondre `m` au
script puis donner le dossier, ou `LYRA_MUSIC_FOLDER=/srv/musique`. Les morceaux restent où ils
sont. Le compte de Lyrathek prend le numéro de celui à qui appartient le dossier ; le script ajoute au
besoin les lignes `lxc.idmap` du conteneur et l'autorisation dans `/etc/subuid` et `/etc/subgid`.

- **Dossier qui appartient à root :** un conteneur non privilégié ne peut pas y écrire. Le script
  propose de le donner à Lyrathek (`LYRA_MUSIC_CHOWN=1`) : seul le propriétaire des fichiers change.
- **Partage Windows ou Samba monté par root :** le remonter avec les options `uid=101500,gid=101500`.
- **Sauvegardes :** celles de Proxmox ne contiennent pas ce dossier.

**Navidrome est déjà installé ailleurs :** répondre `0` à « Installer Navidrome », ou
`LYRA_WITH_NAVIDROME=0`. L'assistant demande son adresse et un compte administrateur. Lyrathek ne crée
et ne change aucun compte de ce Navidrome pendant l'installation. Les deux doivent lire le même
dossier : l'assistant compare et prévient si ce n'est pas le cas.

**Disque ou NAS débranché :** Lyrathek ne range plus rien tant que le dossier est vide, `lyra status` le
dit et `/api/status` répond 503. Rebrancher, puis redémarrer le conteneur. Pour repartir exprès d'un
dossier vidé à la main, y créer un dossier quelconque.

### Au quotidien

Dans la console du conteneur (ou `pct exec <numéro> -- lyra …` sur le serveur) :

| Commande | Effet |
|---|---|
| `lyra status` | dit si tout fonctionne |
| `lyra link` | redonne l'adresse de l'assistant |
| `lyra logs` | montre le journal |
| `lyra update <fichier>` | met à jour, après une sauvegarde ; revient seul en arrière si la nouvelle version ne démarre pas |
| `lyra rollback` | revient à la version d'avant ; avec `--data`, à ses données aussi |
| `lyra backup` | sauvegarde complète : Lyrathek, réglages, comptes Navidrome (pas la musique) |
| `lyra restore <fichier>` | restaure une sauvegarde, même dans un conteneur neuf |
| `lyra ytdlp` | met yt-dlp à jour tout de suite (il l'est aussi chaque nuit) |

Depuis le serveur Proxmox, `bash lyrathek-proxmox.sh update <numéro>` met à jour avec la version jointe
au fichier. L'onglet Admin sauvegarde et restaure aussi les données de Lyrathek. Pour la supervision,
`/api/status` répond 200 si tout va bien et 503 si Navidrome ou la musique manque.

`lyra rollback` ne ramène pas Navidrome en arrière : sa base est sauvegardée avant chaque mise à jour,
dans `/var/lib/navidrome/backup`.

## Installer avec Docker

Pour un serveur loué, un NAS ou un ordinateur sans Proxmox, classique ou ARM. Il faut Docker avec
Compose 2.24 ou plus récent. Dans le dossier du code :

```sh
docker compose up -d --build
docker compose exec lyra lyra link      # adresse de l'assistant de démarrage
```

La musique va dans `./music`, les données de Lyrathek et de Navidrome dans `./data`. Pour changer un
dossier, un port ou le compte propriétaire des fichiers, copier
[docker/env.example](docker/env.example) en `.env` à côté de `compose.yaml` et le remplir.

- **Navidrome déjà installé ailleurs :**
  `docker compose -f compose.navidrome-ailleurs.yaml up -d --build`. Mettre dans `MUSIC_DIR` le
  dossier que lit ce Navidrome. S'il est sur le même serveur, son adresse dans l'assistant est
  `http://host.docker.internal:4533`.
- **Musique déjà là :** mettre son dossier dans `MUSIC_DIR`, et dans `PUID` et `PGID` les numéros du
  compte à qui elle appartient (`stat -c '%u %g' dossier`). Un dossier de root doit d'abord changer de
  propriétaire.
- **Serveur ouvert sur Internet :** ne pas laisser les mots de passe passer sans HTTPS. Avec deux noms
  de domaine qui mènent au serveur, notés dans `.env`,
  `docker compose -f compose.yaml -f compose.https.yaml up -d --build` s'occupe des certificats.
- **Derrière un proxy ou un tunnel déjà là :** mettre `LYRA_HTTP=127.0.0.1:8095` et
  `NAVIDROME_HTTP=127.0.0.1:4533` dans `.env`, puis `LYRA_PUBLIC_URL`, `LYRA_LISTEN_URL` et
  `LYRA_TRUSTED_PROXIES`.
- **Sans questions :** donner `LYRA_NAVIDROME_URL`, `LYRA_NAVIDROME_USER` et
  `LYRA_NAVIDROME_PASSWORD` dans `.env`.

YouTube refuse souvent les serveurs loués. L'assistant et l'onglet Admin testent les
téléchargements ; le reste de Lyrathek marche sans eux.

**Mettre à jour :** remplacer le code, puis `docker compose up -d --build`. Les données de Lyrathek sont
sauvegardées avant le premier démarrage de la nouvelle version. yt-dlp se met à jour seul chaque jour.

**Revenir en arrière :** remettre l'ancien code, relancer la même commande, et au besoin restaurer la
sauvegarde dans l'onglet Admin.

**Tout sauvegarder :** `docker compose stop`, copier `data`, `docker compose start`.

## Lancer Lyrathek à la main

Il faut Python 3.11 ou plus récent, `ffmpeg` et un Navidrome qui lit le même dossier de musique.

```sh
python3 -m venv venv
venv/bin/pip install -r requirements.txt -r requirements-ytdlp.txt
sudo mkdir -p /etc/lyra /var/lib/lyra /music     # à donner au compte qui lance Lyrathek
PATH=$PWD/venv/bin:$PATH venv/bin/python -m lyra
```

Au premier démarrage, Lyrathek affiche une adresse avec un code. On l'ouvre dans le navigateur (port
8095) et l'assistant demande la langue, le compte administrateur, le dossier de musique, les
téléchargements et la présentation. Il s'arrête dès que le compte existe, et sans le code personne
d'autre ne peut faire l'installation.

Pour installer sans questions, donner `LYRA_NAVIDROME_URL`, `LYRA_NAVIDROME_USER` et
`LYRA_NAVIDROME_PASSWORD` dans le fichier de réglages ou en variables d'environnement. Si le
Navidrome est neuf, Lyrathek y crée ce compte administrateur.

## Emplacements

| Quoi | Où | Réglage |
|---|---|---|
| Réglages | `/etc/lyra/lyra.env` | variable `LYRA_CONFIG` |
| Données de Lyrathek | `/var/lib/lyra` | `LYRA_DATA_DIR` |
| Musique | `/music` | `LYRA_MUSIC_DIR` |

Tous les réglages sont décrits dans [lyra.env.example](lyra.env.example).

## Le code

| Fichier | Rôle |
|---|---|
| `config.py` | tous les réglages, lus à un seul endroit |
| `core.py` | d'une demande à un morceau tagué : identifier, vérifier, télécharger |
| `library.py` | ranger, retrouver, mettre à la corbeille, paroles, relecture par Navidrome |
| `backup.py` | sauvegarde et restauration des données |
| `setup.py`, `setup.html` | l'assistant de démarrage |
| `pace.py` | accord pour télécharger, limites par heure et pauses |
| `i18n.py`, `locales/` | les langues : le français est dans le code, les autres dans `locales/` |
| `web.py`, `web.html` | le site, la file d'attente, les tâches de nuit |
| `playlists.py`, `fetes.py`, `playlist_cover.py` | playlists importées, automatiques, de fêtes, et leurs pochettes |
| `smart_search.py`, `shazam_id.py`, `title_tidy.py`, `cover_art.py`, `lyrics.py` | recherche, reconnaissance, titres, pochettes, paroles |
| `navidrome.py`, `db.py`, `invites.py` | Navidrome, inscriptions, codes d'invitation |

Tests : `pip install pytest`, puis `python -m pytest`.
