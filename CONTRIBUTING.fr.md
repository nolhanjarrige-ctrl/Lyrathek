# Contribuer à Lyrathek

[In English](CONTRIBUTING.md)

Les tickets et les propositions de code (« pull requests ») sont bienvenus, en français ou en anglais. Pour un
grand changement, ouvre d'abord un ticket pour qu'on se mette d'accord sur l'idée. Une faille se signale en
privé : [SECURITY.md](SECURITY.md).

## Démarrer en deux minutes

Il faut Python 3.11 ou plus récent et `ffmpeg`. Pas de Navidrome, pas de Docker, rien à construire.

```sh
git clone https://github.com/nolhanjarrige-ctrl/Lyrathek.git && cd Lyrathek
python3 -m venv venv
venv/bin/pip install -r requirements.txt -r requirements-ytdlp.txt pytest ruff
venv/bin/python dev.py
```

Ouvre <http://localhost:8095> et connecte-toi avec `ana` / `motdepasse-ana` (administrateur) ou `bob` /
`motdepasse-bob`. Un petit faux Navidrome donne quelques albums. Le site redémarre tout seul quand un fichier
Python change ; pour les pages, recharge le navigateur. Pour essayer de vrais téléchargements, voir « Lancer
Lyrathek à la main » dans le [README](README.fr.md).

## S'y retrouver

[docs/architecture.fr.md](docs/architecture.fr.md) explique comment les morceaux vont ensemble.

| Je veux changer… | C'est dans |
|---|---|
| les couleurs, les tailles | `lyra/site/css/tokens.css` |
| un écran | son dossier de `lyra/site/js/`, son fichier de `lyra/site/css/`, les balises dans `lyra/site/index.html` |
| une icône | `lyra/site/icons.svg`, puis `icon("nom")` |
| un texte, une traduction | le texte français dans le code, `lyra/locales/en.json` pour l'anglais |
| une adresse du site | `lyra/server/routes.py` |
| une tâche de fond | `lyra/jobs/` |
| la façon de trouver, télécharger, taguer, ranger un morceau | `lyra/music/`, en commençant par `pipeline.py` |
| un réglage | `lyra/config.py` et `lyra.env.example` |
| l'installation, les mises à jour | `install/` (Proxmox, Debian), `docker/` |

## Les changements courants

**Ajouter une adresse.** Écris une fonction `nom(site, user)` dans le bon fichier de `lyra/server/`, réponds
avec `site.send(200, {...})`, et ajoute une ligne à `ROUTES` dans `routes.py`. Cette ligne dit aussi qui a le
droit de l'appeler ; `tests/test_http.py` vérifie alors les droits tout seul.

**Ajouter un travail de fond.** Marque une fonction de `lyra/jobs/` avec `@job` et donne-la à
`enqueue(user, fn, …)`. Elle est reprise après un redémarrage. Son nom est écrit sur le disque : ne le change pas
sans accepter l'ancien.

**Ajouter un réglage.** Une ligne dans `lyra/config.py`, une dans `lyra.env.example`. Sa valeur par défaut ne doit
rien changer pour ceux qui utilisent déjà Lyrathek.

**Ajouter un texte.** Écris-le en français : `tr("Bonjour {nom}", nom=x)` en Python, `[[Bonjour]]` en HTML,
`` T`Bonjour ${x}` `` en JavaScript. Mets l'anglais dans `lyra/locales/en.json`. Un test donne la liste des
textes oubliés ou inutiles.

**Ajouter une langue.** Copie `lyra/locales/en.json` en `<code>.json`, traduis les valeurs, et ajoute la langue à
`LANGUAGES` dans `lyra/i18n.py`.

**Changer les pages.** HTML, CSS et modules JavaScript tels quels, sans outil. Deux règles : tout ce qui vient du
serveur passe par `esc()` avant d'entrer dans du HTML, et un module qui retient quelque chose de la personne
connectée l'oublie dans `onReset` (`js/common/session.js`).

## Avant d'envoyer

```sh
venv/bin/ruff check .
venv/bin/pytest -q --ignore tests/browser --ignore tests/test_install.py    # 30 secondes
venv/bin/pytest -q                                                          # tout, 3 minutes
```

`tests/browser` ouvre le site dans un vrai navigateur ; il est sauté sans Node.js et Playwright :
`npm install --global playwright && npx playwright install chromium`. `tests/test_install.py` lance les scripts
d'installation dans un faux système, sous Linux seulement. GitHub lance tout sur chaque proposition.

Ce qu'on attend :

- un test avec chaque correction ;
- une installation existante qui se met à jour garde ses réglages, ses données et ses adresses ;
- peu de dépendances : d'abord ce que Python fournit, et rien qui se charge depuis un autre site ;
- de petits fichiers et de courts commentaires qui disent pourquoi. Ils sont en français, mais l'anglais convient
  dans une contribution ;
- pas de pair à pair.

## Publier une version (mainteneurs)

Change `lyra/__init__.py` et `CHANGELOG.md`, envoie `main`, puis crée la version `v<version>` sur GitHub. Les
fichiers et l'image Docker se fabriquent tout seuls en quelques minutes.
