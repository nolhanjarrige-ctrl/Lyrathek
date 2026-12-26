# Contributing to Lyrathek

[En français](CONTRIBUTING.fr.md)

Issues and pull requests are welcome, in English or French. For a large change, open an issue first so we can
agree on the idea. Report a vulnerability in private: [SECURITY.md](SECURITY.md).

## Start in two minutes

You need Python 3.11 or newer and `ffmpeg`. No Navidrome, no Docker, nothing to build.

```sh
git clone https://github.com/nolhanjarrige-ctrl/Lyrathek.git && cd Lyrathek
python3 -m venv venv
venv/bin/pip install -r requirements.txt -r requirements-ytdlp.txt pytest ruff
venv/bin/python dev.py
```

Open <http://localhost:8095> and sign in as `ana` / `motdepasse-ana` (administrator) or `bob` /
`motdepasse-bob`. A small fake Navidrome gives a few albums. The site restarts by itself when a Python file
changes; for the pages, reload the browser. To try real downloads, see “Run it by hand” in the
[README](README.md).

## Find your way

[docs/architecture.md](docs/architecture.md) explains how the parts fit together.

| I want to change… | Look in |
|---|---|
| colours, sizes | `lyra/site/css/tokens.css` |
| a screen | its folder in `lyra/site/js/`, its file in `lyra/site/css/`, the markup in `lyra/site/index.html` |
| an icon | `lyra/site/icons.svg`, then `icon("name")` |
| a text, a translation | the French text in the code, `lyra/locales/en.json` for English |
| an address of the site | `lyra/server/routes.py` |
| a background task | `lyra/jobs/` |
| how a song is found, downloaded, tagged, filed | `lyra/music/`, starting with `pipeline.py` |
| a setting | `lyra/config.py` and `lyra.env.example` |
| installation, updates | `install/` (Proxmox, Debian), `docker/` |

## Common changes

**Add an address.** Write a function `name(site, user)` in the right file of `lyra/server/`, answer with
`site.send(200, {...})`, and add a line to `ROUTES` in `routes.py`. The line also says who may call it;
`tests/test_http.py` then checks the access rights by itself.

**Add a background job.** Mark a function of `lyra/jobs/` with `@job` and give it to `enqueue(user, fn, …)`.
It is resumed after a restart. Its name is written to disk: do not rename it without accepting the old name.

**Add a setting.** One line in `lyra/config.py`, one in `lyra.env.example`. The default must not change
anything for people who already use Lyrathek.

**Add a text.** Write it in French: `tr("Bonjour {nom}", nom=x)` in Python, `[[Bonjour]]` in HTML,
`` T`Bonjour ${x}` `` in JavaScript. Add the English to `lyra/locales/en.json`. A test lists missing and
unused texts.

**Add a language.** Copy `lyra/locales/en.json` to `<code>.json`, translate the values, and add the language to
`LANGUAGES` in `lyra/i18n.py`.

**Change the pages.** Plain HTML, CSS and JavaScript modules, no framework. Two rules: anything that comes from
the server goes through `esc()` before being put in HTML, and a module that remembers something about the
signed-in person forgets it in `onReset` (`js/common/session.js`).

## Before you send it

```sh
venv/bin/ruff check .
venv/bin/pytest -q --ignore tests/browser --ignore tests/test_install.py    # 30 seconds
venv/bin/pytest -q                                                          # everything, 3 minutes
```

`tests/browser` runs the site in a real browser and is skipped without Node.js and Playwright:
`npm install --global playwright && npx playwright install chromium`. `tests/test_install.py` runs the
installation scripts in a fake system, on Linux only. GitHub runs everything on each pull request.

What we expect:

- a test with each fix;
- an existing installation that updates keeps its settings, its data and its addresses;
- few dependencies: the Python standard library first, and nothing loaded from another site;
- small files and short comments that say why. They are in French, but English is fine in a contribution;
- no peer-to-peer.

## Publish a version (maintainers)

Change `lyra/__init__.py` and `CHANGELOG.md`, push `main`, then create the release `v<version>` on GitHub.
The files and the Docker image are made automatically in a few minutes.
