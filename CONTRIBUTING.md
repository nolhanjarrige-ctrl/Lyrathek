# Contributing · Contribuer

Issues and pull requests are welcome in English or French.
Les tickets et les propositions sont bienvenus en français ou en anglais.

```sh
python3 -m venv venv && venv/bin/pip install -r requirements.txt pytest ruff
venv/bin/pytest -q && venv/bin/ruff check --select F .
```

- `ffmpeg` is needed by the tests. / Les tests ont besoin de `ffmpeg`.
- Texts are written in French in the code and translated in `lyra/locales/en.json`; a test finds missing
  ones. / Les textes sont en français dans le code et traduits dans ce fichier ; un test trouve les oublis.
- Where things are: `lyra/server/routes.py` lists every address of the site, `lyra/jobs/` the background
  tasks, `lyra/music/` the path from a request to a filed song. / Où chercher : les adresses du site dans
  `routes.py`, les tâches de fond dans `jobs/`, le trajet d'un morceau dans `music/`.
- No peer-to-peer. / Pas de pair à pair.
- To publish a version: change `lyra/__init__.py` and `CHANGELOG.md`, then push the tag `v<version>`. /
  Pour publier une version : changer ces deux fichiers, puis envoyer l'étiquette `v<version>`.

## The site · Le site

Plain HTML, CSS and JavaScript modules in `lyra/site/`, no build step. /
HTML, CSS et modules JavaScript tels quels dans `lyra/site/`, rien à construire.

| | |
|---|---|
| `index.html`, `setup.html` | the site, the first-run assistant / le site, l'assistant du premier démarrage |
| `icons.svg` | every icon, used as `icon("name")` / toutes les icônes |
| `css/tokens.css` | colours and sizes / couleurs et tailles |
| `css/components.css` | cards, buttons, lists… then one file per screen / éléments communs, puis un fichier par écran |
| `js/main.js` | start / démarrage |
| `js/common/` | server calls, texts, icons, tabs, session / appels, textes, icônes, onglets, session |
| `js/feed/`, `library/`, `player/`, `adds/`, `stats/`, `admin/` | one folder per screen / un dossier par écran |

- `LYRA_DEV=1 python -m lyra` rereads these files each time the page is opened. /
  relit ces fichiers à chaque ouverture de la page.
- Texts: `[[texte]]` in HTML, `` T`texte ${x}` `` in JavaScript. / Textes : ces deux écritures.
- A module that keeps something about the signed-in person must forget it in `onReset` (`js/common/session.js`). /
  Un module qui garde quelque chose de la personne connectée doit l'oublier dans `onReset`.
- Anything coming from the server goes through `esc()` before being put in HTML. /
  Tout texte venu du serveur passe par `esc()` avant d'entrer dans du HTML.
- Browser tests need Node.js and [Playwright](https://playwright.dev), and are skipped without them:
  `npm install --global playwright && npx playwright install chromium`. /
  Les tests dans un navigateur ont besoin de ces deux outils ; sans eux, ils sont sautés.
