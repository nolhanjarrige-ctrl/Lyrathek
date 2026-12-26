# How Lyrathek is built

[En français](architecture.fr.md)

Lyrathek is one Python program. It serves a web page, keeps a queue of work, and talks to Navidrome, which owns
the accounts and the music library. There is no framework and no build step.

```
browser ──► lyra/server ──► lyra/jobs ──► lyra/music ──► music folder ──► Navidrome
            answers now     works later    one song        read by
```

A folder may call the ones on its right, never the ones on its left. `tests/test_modules.py` checks it.

## The path of a request

1. The page (`site/js/search/bar.js`) sends the text to `POST /api/send`.
2. `server/app.py` finds the address in `server/routes.py`, checks who is asking, and calls the function.
3. That function puts a job in the queue (`jobs/work.py`) and answers at once.
4. The worker runs the job (`jobs/requests.py`), which calls `music/pipeline.py`: identify, download, check,
   tag, then file the song, or ask when unsure.
5. Messages go to the person's feed (`jobs/store.py`). The page reads it every few seconds.
6. `jobs/arrivals.py` waits until Navidrome sees the song, then says it is ready.

## The folders

| | |
|---|---|
| `lyra/server/` | the web server: `routes.py` lists every address, `app.py` checks the rights and starts everything, `auth.py` sessions, then one file per subject |
| `lyra/jobs/` | work done in the background: `work.py` the queue, `store.py` the shared data, `nightly.py` the night, then one file per subject |
| `lyra/music/` | one song: `sources.py` reads links, `identify.py` finds title and artist, `versions.py` and `same_sound.py` find a remix by comparing sounds, `style.py` and `style_ear.py` guess the style of a sound (`tools/learn_styles.py` teaches it), `download.py` yt-dlp, `tags.py` and `details.py` the tags, `filing.py`, `library.py`, `pending.py` songs waiting for an answer, `history.py` additions and undo |
| `lyra/site/` | the pages: `index.html`, `setup.html`, `css/`, `js/` with one folder per screen |
| `lyra/*.py` | shared by all: `config.py` settings, `navidrome.py`, `db.py`, `i18n.py`, `files.py` serves `site/`; and `setup.py`, `backup.py`, `updates.py`, `stats.py`, `invites.py` |
| `install/`, `docker/` | installation and updates, with automatic return to the previous version |

## What runs

One thread per web request, one worker for the queue (one download at a time, on purpose), and a few loops:
arrivals, night tasks, covers, statistics, accounts. `main()` in `server/app.py` starts them all.

## What is kept

Everything is in the data folder: JSON files, each described in `jobs/store.py`; `lyra.db` for accounts and
invitations; `stats.db` for statistics; `trash/` for removed songs. Two rules:

- change a shared store with its lock, then call `save()`;
- a new version must read the files of the previous ones.

## The page

`files.py` serves `site/` under an address that contains a fingerprint of all the files, so a browser never mixes
two versions. With `LYRA_DEV=1`, it reads them again at each page load.
