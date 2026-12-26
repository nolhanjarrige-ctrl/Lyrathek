# Comment Lyrathek est construit

[In English](architecture.md)

Lyrathek est un seul programme Python. Il sert une page web, tient une file de travail, et parle à Navidrome, qui
possède les comptes et la bibliothèque musicale. Pas de framework, rien à construire.

```
navigateur ──► lyra/server ──► lyra/jobs ──────► lyra/music ──► dossier de musique ──► Navidrome
               répond tout     travaille plus    un morceau     lu par
               de suite        tard
```

Un dossier peut appeler ceux à sa droite, jamais ceux à sa gauche. `tests/test_modules.py` le vérifie.

## Le trajet d'une demande

1. La page (`site/js/search/bar.js`) envoie le texte à `POST /api/send`.
2. `server/app.py` trouve l'adresse dans `server/routes.py`, vérifie qui demande, et appelle la fonction.
3. Cette fonction met un travail dans la file (`jobs/work.py`) et répond tout de suite.
4. Le travail est fait (`jobs/requests.py`) avec `music/pipeline.py` : identifier, télécharger, vérifier, taguer,
   puis ranger le morceau, ou demander en cas de doute.
5. Les messages vont dans le fil de la personne (`jobs/store.py`). La page le relit toutes les quelques secondes.
6. `jobs/arrivals.py` attend que Navidrome voie le morceau, puis annonce qu'il est disponible.

## Les dossiers

| | |
|---|---|
| `lyra/server/` | le serveur web : `routes.py` liste toutes les adresses, `app.py` vérifie les droits et démarre tout, `auth.py` les connexions, puis un fichier par sujet |
| `lyra/jobs/` | ce qui se fait en arrière-plan : `work.py` la file, `store.py` les données partagées, `nightly.py` la nuit, puis un fichier par sujet |
| `lyra/music/` | un morceau : `sources.py` lit les liens, `identify.py` trouve titre et artiste, `versions.py` et `same_sound.py` retrouvent un remix en comparant les sons, `style.py` et `style_ear.py` devinent le style d'un son (appris par `tools/learn_styles.py`), `download.py` yt-dlp, `tags.py` et `details.py` les tags, `filing.py`, `library.py`, `pending.py` les morceaux qui attendent une réponse, `history.py` les ajouts et le retrait |
| `lyra/site/` | les pages : `index.html`, `setup.html`, `css/`, `js/` avec un dossier par écran |
| `lyra/*.py` | commun à tous : `config.py` les réglages, `navidrome.py`, `db.py`, `i18n.py`, `files.py` sert `site/` ; et `setup.py`, `backup.py`, `updates.py`, `stats.py`, `invites.py` |
| `install/`, `docker/` | installation et mises à jour, avec retour automatique à la version précédente |

## Ce qui tourne

Un fil d'exécution par demande web, un seul pour la file (un téléchargement à la fois, exprès), et quelques
boucles : arrivées, tâches de nuit, pochettes, statistiques, comptes. `main()` dans `server/app.py` les démarre
toutes.

## Ce qui est gardé

Tout est dans le dossier de données : des fichiers JSON, chacun décrit dans `jobs/store.py` ; `lyra.db` pour les
comptes et les invitations ; `stats.db` pour les statistiques ; `trash/` pour les morceaux retirés. Deux règles :

- changer une donnée partagée avec son verrou, puis appeler `save()` ;
- une nouvelle version doit savoir lire les fichiers des précédentes.

## La page

`files.py` sert `site/` à une adresse qui contient l'empreinte de tous les fichiers : un navigateur ne mélange donc
jamais deux versions. Avec `LYRA_DEV=1`, ils sont relus à chaque ouverture de la page.
