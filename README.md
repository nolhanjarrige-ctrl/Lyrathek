# Lyra

Demander, ranger et écouter sa musique, chez soi, avec [Navidrome](https://www.navidrome.org/).

> En construction : le cœur fonctionne, l'installation automatique (Proxmox, Docker) et la
> traduction anglaise arrivent ensuite.

On écrit un titre, on colle un lien ou on fait écouter un son. Lyra identifie le morceau, le
télécharge, écrit ses tags et sa pochette, le range dans `Artiste/Album/` et prévient Navidrome.
Quand Lyra n'est pas sûr, il demande : rien n'entre dans la bibliothèque sans accord.

Lyra est prévu pour un usage personnel. Vous êtes responsable de ce que vous téléchargez.

## Lancer Lyra à la main

Il faut Python 3.11 ou plus récent, `ffmpeg` et un Navidrome qui lit le même dossier de musique.

```sh
python3 -m venv venv
venv/bin/pip install -r requirements.txt
sudo mkdir -p /etc/lyra && sudo cp lyra.env.example /etc/lyra/lyra.env   # puis le remplir
venv/bin/python -m lyra
```

Le site répond sur le port 8095. Le compte `LYRA_NAVIDROME_USER` en est l'administrateur.
Si un réglage manque, Lyra ne démarre pas et dit lequel.

## Emplacements

| Quoi | Où | Réglage |
|---|---|---|
| Réglages | `/etc/lyra/lyra.env` | variable `LYRA_CONFIG` |
| Données de Lyra | `/var/lib/lyra` | `LYRA_DATA_DIR` |
| Musique | `/music` | `LYRA_MUSIC_DIR` |

Tous les réglages sont décrits dans [lyra.env.example](lyra.env.example).

## Le code

| Fichier | Rôle |
|---|---|
| `config.py` | tous les réglages, lus à un seul endroit |
| `core.py` | d'une demande à un morceau tagué : identifier, vérifier, télécharger |
| `library.py` | ranger, retrouver, mettre à la corbeille, paroles, relecture par Navidrome |
| `web.py`, `web.html` | le site, la file d'attente, les tâches de nuit |
| `playlists.py`, `fetes.py`, `playlist_cover.py` | playlists importées, automatiques, de fêtes, et leurs pochettes |
| `smart_search.py`, `shazam_id.py`, `title_tidy.py`, `cover_art.py`, `lyrics.py` | recherche, reconnaissance, titres, pochettes, paroles |
| `navidrome.py`, `db.py`, `invites.py` | Navidrome, inscriptions, codes d'invitation |

Tests : `pip install pytest`, puis `python -m pytest`.
