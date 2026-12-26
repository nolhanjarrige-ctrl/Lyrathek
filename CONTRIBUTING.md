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
