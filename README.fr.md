# Lyrathek

[English](README.md) · **Français**

Demander, ranger et écouter sa musique, chez soi, avec [Navidrome](https://www.navidrome.org/).

![L'assistant de démarrage, la page de demande et la bibliothèque](docs/apercu.png)

> Lyrathek s'installe sur Proxmox avec un script, ou partout ailleurs avec Docker,
> et se règle dans le navigateur, en français ou en anglais.

- [Installer sur Proxmox](#installer-sur-proxmox)
- [Installer avec Docker](#installer-avec-docker)
- [Utiliser une musique et un Navidrome déjà là](#utiliser-une-musique-et-un-navidrome-déjà-là)
- [Écouter](#écouter) · [En cas de problème](#en-cas-de-problème) · [Vie privée](#vie-privée) · [Licence](#licence)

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

Il faut Proxmox VE 8 ou plus récent. Dans le Shell du serveur, en root :

```sh
curl -fLO https://github.com/nolhanjarrige-ctrl/Lyrathek/releases/latest/download/lyrathek-proxmox.sh && bash lyrathek-proxmox.sh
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
| `lyra update` | télécharge la dernière version (ou prend le fichier donné) et met à jour, après une sauvegarde ; revient seul en arrière si la nouvelle version ne démarre pas |
| `lyra rollback` | revient à la version d'avant ; avec `--data`, à ses données aussi |
| `lyra backup [fichier]` | sauvegarde complète : Lyrathek, réglages, comptes Navidrome (pas la musique) |
| `lyra restore <fichier>` | restaure une sauvegarde, même dans un conteneur neuf |
| `lyra ytdlp` | met yt-dlp à jour tout de suite (il l'est aussi chaque nuit) |

Une mise à jour arrête le site quelques instants. Si elle est coupée (courant, fenêtre fermée), relancer
`lyra update`, ou attendre la nuit : elle est finie, ou annulée. Après un passage à une nouvelle version de
Debian, qui change Python, `lyra update` reconstruit Lyrathek.

**Mises à jour automatiques :** coupées au départ, elles s'activent dans l'onglet Admin. Chaque nuit,
Lyrathek demande à GitHub s'il y a une nouvelle version, vérifie son empreinte et l'installe. Les données
sont sauvegardées avant, et l'ancienne version revient si la nouvelle ne démarre pas. Celle-là n'est
alors plus proposée d'office. Activer ce réglage, c'est faire confiance aux versions publiées ici.

Depuis le serveur Proxmox, `bash lyrathek-proxmox.sh update <numéro>` met à jour avec la version jointe
au fichier. L'onglet Admin sauvegarde et restaure aussi les données de Lyrathek. Pour la supervision,
`/api/status` répond 200 si tout va bien et 503 si Navidrome ou la musique manque.

`lyra rollback` ne ramène pas Navidrome en arrière : sa base est sauvegardée avant chaque mise à jour,
dans `/var/lib/navidrome/backup`.

## Installer avec Docker

Pour un serveur loué, un NAS ou un ordinateur sans Proxmox, classique ou ARM. Il faut Docker avec
Compose 2.24 ou plus récent :

```sh
git clone https://github.com/nolhanjarrige-ctrl/Lyrathek.git && cd Lyrathek
docker compose up -d
docker compose exec lyra lyra link      # adresse de l'assistant de démarrage
```

La musique va dans `./music`, les données de Lyrathek et de Navidrome dans `./data`. Pour changer un
dossier, un port ou le compte propriétaire des fichiers, copier
[docker/env.example](docker/env.example) en `.env` à côté de `compose.yaml` et le remplir.

- **Navidrome déjà installé ailleurs :**
  écrire `COMPOSE_FILE=compose.navidrome-ailleurs.yaml` dans `.env` avant de démarrer. Mettre dans `MUSIC_DIR` le
  dossier que lit ce Navidrome. S'il est sur le même serveur, son adresse dans l'assistant est
  `http://host.docker.internal:4533`.
- **Musique déjà là :** mettre son dossier dans `MUSIC_DIR`, et dans `PUID` et `PGID` les numéros du
  compte à qui elle appartient (`stat -c '%u %g' dossier`). Un dossier de root doit d'abord changer de
  propriétaire.
- **Serveur ouvert sur Internet :** ne pas laisser les mots de passe passer sans HTTPS. Avec deux noms
  de domaine qui mènent au serveur, écrire dans `.env`, avant de démarrer :

  ```sh
  COMPOSE_FILE=compose.yaml:compose.https.yaml
  LYRA_DOMAIN=lyra.exemple.fr
  MUSIC_DOMAIN=musique.exemple.fr
  ```

  Caddy s'occupe alors des certificats.
- **Derrière un proxy ou un tunnel déjà là :** mettre `LYRA_HTTP=127.0.0.1:8095` et
  `NAVIDROME_HTTP=127.0.0.1:4533` dans `.env`, puis `LYRA_PUBLIC_URL`, `LYRA_LISTEN_URL` et
  `LYRA_TRUSTED_PROXIES`.
- **Sans questions :** donner `LYRA_NAVIDROME_URL`, `LYRA_NAVIDROME_USER` et
  `LYRA_NAVIDROME_PASSWORD` dans `.env`.

`COMPOSE_FILE` donne les fichiers à utiliser, séparés par `:` (`;` sous Windows). Une fois dans `.env`, toutes
les commandes s'écrivent simplement `docker compose …`. Si tu tapais `-f compose.https.yaml`, écris cette ligne
maintenant : un seul `docker compose up -d` sans le `-f` couperait HTTPS.

`docker compose exec lyra lyra` donne les commandes disponibles avec Docker : `link`, `ytdlp`, `backup`,
`restore`, `invites`. Les autres du tableau plus haut sont pour Proxmox et Debian ; ici, c'est
`docker compose ps`, `docker compose logs lyra` et `docker compose restart lyra`.

YouTube refuse souvent les serveurs loués. L'assistant et l'onglet Admin testent les
téléchargements ; le reste de Lyrathek marche sans eux.

**Mettre à jour tout seul :** ajouter `compose.maj-auto.yaml` à `COMPOSE_FILE` dans `.env`, lancer
`docker compose up -d`, puis activer les mises à jour dans l'onglet Admin :

```sh
COMPOSE_FILE=compose.yaml:compose.maj-auto.yaml                      # ou, avec HTTPS :
COMPOSE_FILE=compose.yaml:compose.https.yaml:compose.maj-auto.yaml
```

Ce fichier ajoute un petit conteneur qui remplace celui de Lyrathek. Il a accès à Docker, donc à tout le
serveur : c'est pour cela qu'il n'est pas là d'office. Il faut Linux, et l'image publiée (une image
construite sur place n'est pas remplacée). Navidrome et les fichiers `compose` ne changent pas.

**Mettre à jour à la main :** `git pull && docker compose pull && docker compose up -d`. Les données de Lyrathek sont
sauvegardées avant le premier démarrage de la nouvelle version. yt-dlp se met à jour seul chaque jour.

**Revenir en arrière :** mettre `LYRA_IMAGE=ghcr.io/nolhanjarrige-ctrl/lyrathek:<version>` dans `.env`,
`docker compose up -d`, et au besoin restaurer la sauvegarde dans l'onglet Admin.

**Construire l'image soi-même :** `docker compose up -d --build`.

**Tout sauvegarder :** `docker compose stop`, copier `data`, `docker compose start`.

## Écouter

L'onglet Écouter du site est un lecteur : bibliothèque, recherche, playlists, favoris, file de lecture, et
commandes sur l'écran verrouillé du téléphone. Playlists et favoris sont ceux de Navidrome.

L'onglet Stats (mode complet) montre les artistes, morceaux et albums les plus écoutés, une carte du monde des
artistes, les heures d'écoute et le bilan de chaque année, que la musique ait été jouée sur le site ou dans une
application.

Pour écouter sans réseau, il faut une application Subsonic, avec le même identifiant et le même mot de
passe. L'adresse à lui donner est celle de Navidrome (port 4533), pas celle de Lyrathek. Pour écouter hors
de chez soi, il faut un accès HTTPS ou un VPN.

Les autres personnes s'inscrivent avec un code d'invitation, créé dans l'onglet Admin.

## En cas de problème

| Ce qui se passe | Quoi faire |
|---|---|
| L'adresse de l'assistant est perdue | `lyra link` la redonne (Docker : `docker compose exec lyra lyra link`) |
| « bloqué par YouTube » | fréquent sur un serveur loué ; sinon attendre un peu, puis `lyra ytdlp` (Docker : `docker compose exec lyra lyra ytdlp`) |
| Un morceau ajouté n'apparaît pas | Navidrome et Lyrathek doivent lire le même dossier ; Navidrome met une minute à le relire |
| L'application refuse de se connecter | lui donner l'adresse de Navidrome (port 4533) |
| « disque ou NAS débranché » | le rebrancher, puis redémarrer le conteneur |
| Autre chose | `lyra logs`, ou `docker compose logs lyra`, puis ouvrir un ticket sans y coller de mot de passe |

## Vie privée

Lyrathek n'envoie aucune donnée au projet : il demande seulement à GitHub le numéro de la dernière version,
si les mises à jour automatiques sont actives ou quand l'administrateur la cherche. Ses pages ne chargent ni police ni script d'un autre site.
Les petites images des résultats viennent, elles, de YouTube et de Deezer.
Pour faire son travail, le serveur interroge YouTube et YouTube Music, Shazam (l'empreinte du son à
reconnaître), les sites des liens collés, iTunes et Deezer (titre, artiste, album et pochette) et LRCLIB
(paroles). `LYRA_LYRICS=0` coupe les paroles. Avec `LYRA_LISTENBRAINZ_USER`, il lit les artistes préférés de ce
compte sur ListenBrainz, sans rien y envoyer d'autre que le nom du compte.

Les statistiques restent sur ton serveur. Chaque compte ne voit que les siennes, sauf celles que d'autres
choisissent de montrer. Pour la carte du monde, le serveur envoie à MusicBrainz les noms des artistes
écoutés, et rien d'autre ; `LYRA_ARTIST_COUNTRIES=0` coupe ces questions.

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

| Quoi | Proxmox ou Debian | Docker | À la main |
|---|---|---|---|
| Réglages | `/etc/lyra/lyra.env` | `.env`, puis `data/lyra.env` | variable `LYRA_CONFIG`, ou `/etc/lyra/lyra.env` |
| Données de Lyrathek | `/var/lib/lyra` | `data/lyra` | `LYRA_DATA_DIR`, ou `/var/lib/lyra` |
| Musique | `/music` | `MUSIC_DIR`, ou `music` | `LYRA_MUSIC_DIR`, ou `/music` |
| Sauvegardes de chaque nuit | `/var/lib/lyra/backups` | `data/lyra/backups` | `backups` dans les données |
| `lyra backup` | `/var/backups/lyra` | `data/lyra/backups` | |

Avec Proxmox et Debian, `LYRA_MUSIC_DIR` et `LYRA_YTDLP` sont sans effet : le service prend toujours `/music` et
son propre yt-dlp. Monter plutôt le dossier voulu sur `/music`. Tous les réglages sont décrits dans
[lyra.env.example](lyra.env.example) ; après un changement, `lyra restart`.

## Le code

Tout est dans `lyra/`, en trois dossiers et quelques fichiers communs. `server/` peut appeler `jobs/`, qui
peut appeler `music/`, jamais l'inverse : un test le vérifie.

| Dossier ou fichier | Rôle |
|---|---|
| `server/` | le site : `routes.py` (la liste des adresses et qui y a droit), `app.py` (réception, contrôle des droits, démarrage), un module par sujet |
| `jobs/` | la file d'attente (`work.py`), les données gardées (`store.py`), et ce qui tourne en arrière-plan : demandes, artistes suivis, playlists, fêtes, tâches de nuit |
| `music/` | d'une demande à un morceau rangé (`pipeline.py`) : identifier, télécharger, vérifier, taguer, ranger, retrouver |
| `site/`, `files.py` | les pages du site et de l'assistant, leurs styles et leur JavaScript, sans étape de construction (voir [CONTRIBUTING.md](CONTRIBUTING.md)) |
| `config.py` | tous les réglages, lus à un seul endroit |
| `navidrome.py`, `db.py`, `invites.py`, `stats.py` | Navidrome, inscriptions, codes d'invitation, statistiques |
| `setup.py`, `backup.py`, `updates.py` | assistant de démarrage, sauvegarde et restauration, mises à jour |
| `i18n.py`, `locales/` | les langues : le français est dans le code, les autres dans `locales/` |

Pour ajouter une adresse : une fonction dans `server/`, une ligne dans `routes.py`. Pour ajouter une tâche :
une fonction marquée `@job` dans `jobs/`, donnée à la file ; elle est alors reprise après un redémarrage.
Son nom est gardé sur le disque : ne pas le changer sans prévoir l'ancien.

Tests : `pip install pytest`, puis `python -m pytest`.

## Contribuer

Voir [CONTRIBUTING.md](CONTRIBUTING.md). Une faille se signale en privé : [SECURITY.md](SECURITY.md).

## Licence

Le code de Lyrathek est sous [licence MIT](LICENSE). Il utilise [mutagen](https://github.com/quodlibet/mutagen),
sous GPL-2.0-or-later : le programme assemblé, comme l'image Docker, est donc distribué selon les termes de
la GPL. La carte du monde vient de Natural Earth, dans le domaine public. Les polices Inter et Fraunces sont sous licence SIL Open Font, et qrcodejs sous MIT ; leurs textes
sont à côté des fichiers. Navidrome (GPL-3.0), ffmpeg et yt-dlp sont des programmes à part.
