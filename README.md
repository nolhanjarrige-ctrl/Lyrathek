# Lyrathek

**English** · [Français](README.fr.md)

Request, organise and listen to your own music at home, with [Navidrome](https://www.navidrome.org/).

![The setup assistant, the request page and the library](docs/apercu.png)

> Lyrathek installs on Proxmox with a script, or anywhere else with Docker, and is
> set up in the browser, in English or French.

- [Install on Proxmox](#install-on-proxmox)
- [Install with Docker](#install-with-docker)
- [Use music and a Navidrome you already have](#use-music-and-a-navidrome-you-already-have)
- [Listening](#listening) · [Troubleshooting](#troubleshooting) · [Privacy](#privacy) · [License](#license)

Type a title, paste a link or let it hear a song. Lyrathek identifies the track, downloads it, writes its
tags and cover, files it under `Artist/Album/` and tells Navidrome. When it is not sure, it asks: nothing
enters the library without your consent.

Each account picks its language and layout: simple mode hides the statistics and the
advanced settings. You can also upload your own files (MP3, M4A, FLAC, OGG, OPUS).

For the music you already have, “Repair tags” in the Admin page cleans titles and fills in what is missing. It
shows every change first and can undo them; files keep their name and place.

## Downloads

They are off at first. The administrator reads a warning, then turns them on, during setup or in the Admin
page. Without them, Lyrathek still files uploaded music and keeps accounts, playlists and listening.

Lyrathek is meant for personal use. You are responsible for what you download. It is slow on purpose:
20 single tracks per hour and per account, 100 per hour overall, and 5 to 15 minute breaks in large
batches. A single track goes ahead of a large batch.
To find a remix Shazam doesn't know, it also listens to up to 11 results in low quality, then deletes them
(`LYRA_COMPARE=0` turns this off). In the Admin page, you can also turn on style recognition (funk, phonk, techno…),
which helps this search: about 100 MB to download, and 400 MB of free memory while listening. It then listens to up to 15 results.

## Install on Proxmox

You need Proxmox VE 8 or newer. In the server's Shell, as root:

```sh
curl -fLO https://github.com/nolhanjarrige-ctrl/Lyrathek/releases/latest/download/lyrathek-proxmox.sh && bash lyrathek-proxmox.sh
```

The script shows what it will create (an unprivileged Debian container with Lyrathek and Navidrome), then
gives the address to open in your browser. Nothing is created before you press Enter. Music has its own
volume, `/music`, which updates never touch.

To install without questions, set variables before the command, for example
`LYRA_YES=1 LYRA_LANGUAGE=en LYRA_MUSIC_DISK=100 bash lyrathek-proxmox.sh`. The top of
[install/proxmox.sh](install/proxmox.sh) lists them all. On a Debian server without Proxmox, run
`bash install/install.sh` as root from the code folder.

### Use music and a Navidrome you already have

**The music is in a folder of the Proxmox server** (disk, or NAS already mounted): answer `m` to the script
and give the folder, or set `LYRA_MUSIC_FOLDER=/srv/music`. Your tracks stay where they are. Lyrathek's
account takes the number of the folder's owner; if needed, the script adds the container's `lxc.idmap`
lines and the matching permission in `/etc/subuid` and `/etc/subgid`.

- **Folder owned by root:** an unprivileged container cannot write to it. The script offers to give it to
  Lyrathek (`LYRA_MUSIC_CHOWN=1`): only the files' owner changes.
- **Windows or Samba share mounted by root:** remount it with the options `uid=101500,gid=101500`.
- **Backups:** Proxmox backups do not include this folder.

**Navidrome is already installed elsewhere:** answer `0` to “Install Navidrome”, or set
`LYRA_WITH_NAVIDROME=0`. The assistant asks for its address and an administrator account. Lyrathek neither
creates nor changes accounts in that Navidrome during setup. Both must read the same folder: the assistant
compares them and warns you if they do not.

**Disk or NAS unplugged:** Lyrathek files nothing while the folder is empty, `lyra status` says so and
`/api/status` answers 503. Plug it back in, then restart the container. If you emptied the folder yourself,
create any folder in it to start again.

### Day to day

In the container's console (or `pct exec <number> -- lyra …` on the server):

| Command | What it does |
|---|---|
| `lyra status` | tells whether everything works |
| `lyra link` | shows the assistant's address again |
| `lyra logs` | shows the log |
| `lyra update` | downloads the latest version (or takes the file you give) and updates, after a backup; goes back by itself if the new version does not start |
| `lyra rollback` | goes back to the previous version; with `--data`, to its data too |
| `lyra backup [file]` | full backup: Lyrathek, settings, Navidrome accounts (not the music) |
| `lyra restore <file>` | restores a backup, even in a new container |
| `lyra ytdlp` | updates yt-dlp now (it is also updated every night) |

An update stops the site for a few moments. If it is cut off (power, closed window), run `lyra update`
again, or wait for the night: it is finished, or undone. After an upgrade of Debian itself, which changes
Python, `lyra update` rebuilds Lyrathek.

**Automatic updates:** off at first, turned on in the Admin page. Every night, Lyrathek asks GitHub whether there
is a new version, checks its fingerprint and installs it. The data is backed up first, and the previous version
comes back if the new one does not start; that one is then no longer installed by itself. Turning this on means
trusting the versions published here.

From the Proxmox server, `bash lyrathek-proxmox.sh update <number>` updates to the version attached to the
file. The Admin page can also back up and restore Lyrathek's data. For monitoring, `/api/status` answers 200
when all is well and 503 when Navidrome or the music is missing.

`lyra rollback` does not take Navidrome back: its database is backed up before each update, in
`/var/lib/navidrome/backup`.

## Install with Docker

For a rented server, a NAS or a computer without Proxmox, regular or ARM. You need Docker with Compose 2.24
or newer:

```sh
git clone https://github.com/nolhanjarrige-ctrl/Lyrathek.git && cd Lyrathek
docker compose up -d
docker compose exec lyra lyra link      # the setup assistant's address
```

Music goes to `./music`, Lyrathek's and Navidrome's data to `./data`. To change a folder, a port or the
account that owns the files, copy [docker/env.example](docker/env.example) to `.env` next to `compose.yaml`
and fill it in.

- **Navidrome already installed elsewhere:** write `COMPOSE_FILE=compose.navidrome-ailleurs.yaml` in
  `.env` before starting. Set `MUSIC_DIR` to the folder that Navidrome reads. If it is on the same server, its
  address in the assistant is `http://host.docker.internal:4533`.
- **Music already there:** set `MUSIC_DIR` to its folder, and `PUID` and `PGID` to the numbers of the account
  that owns it (`stat -c '%u %g' folder`). A folder owned by root must change owner first.
- **Server open to the Internet:** never let passwords travel without HTTPS. With two domain names pointing
  to the server, write in `.env`, before starting:

  ```sh
  COMPOSE_FILE=compose.yaml:compose.https.yaml
  LYRA_DOMAIN=lyra.example.org
  MUSIC_DOMAIN=music.example.org
  ```

  Caddy then takes care of the certificates.
- **Behind a proxy or tunnel you already have:** set `LYRA_HTTP=127.0.0.1:8095` and
  `NAVIDROME_HTTP=127.0.0.1:4533` in `.env`, then `LYRA_PUBLIC_URL`, `LYRA_LISTEN_URL` and
  `LYRA_TRUSTED_PROXIES`. If Cloudflare is in front of that proxy and visitors all show the same address in the
  log, also set `LYRA_CLOUDFLARE=1`.
- **Without questions:** set `LYRA_NAVIDROME_URL`, `LYRA_NAVIDROME_USER` and `LYRA_NAVIDROME_PASSWORD` in
  `.env`.

`COMPOSE_FILE` lists the files to use, separated by `:` (`;` on Windows). Once it is in `.env`, every command
is a plain `docker compose …`. If you used to type `-f compose.https.yaml`, write that line now: a single
`docker compose up -d` without the `-f` would turn HTTPS off.

`docker compose exec lyra lyra` lists the commands available in Docker: `link`, `ytdlp`, `backup`, `restore`,
`invites`. The others in the table above are for Proxmox and Debian; here, use `docker compose ps`,
`docker compose logs lyra` and `docker compose restart lyra`.

YouTube often refuses rented servers. The assistant and the Admin page test downloads; the rest of Lyrathek
works without them.

**Automatic updates:** add `compose.maj-auto.yaml` to `COMPOSE_FILE` in `.env`, run `docker compose up -d`, then turn
updates on in the Admin page:

```sh
COMPOSE_FILE=compose.yaml:compose.maj-auto.yaml                      # or, with HTTPS:
COMPOSE_FILE=compose.yaml:compose.https.yaml:compose.maj-auto.yaml
```

This file adds a small container that replaces Lyrathek's. It has access to Docker, and so to the whole server:
that is why it is not there by default. It needs Linux and the published image (an image built on the spot is not
replaced). Navidrome and the `compose` files do not change.

**Update by hand:** `git pull && docker compose pull && docker compose up -d`. Lyrathek's data is backed up before the
new version starts for the first time. yt-dlp updates itself every day.

**Go back:** set `LYRA_IMAGE=ghcr.io/nolhanjarrige-ctrl/lyrathek:<version>` in `.env`, run
`docker compose up -d`, and restore the backup in the Admin page if needed.

**Build the image yourself:** `docker compose up -d --build`.

**Back up everything:** `docker compose stop`, copy `data`, `docker compose start`.

## Listening

The site is also a player: home, library, playlists, favourites, queue, and controls on the phone's lock
screen. The bar at the top searches the music you have and requests what is missing; questions and arrivals are
under “Requests”. Playlists and favourites are Navidrome's own.

The Statistics page (full mode) shows top artists, songs and albums, a world map of the artists, listening hours and a
review of each year, whether the music was played on the site or in an app.

To listen offline you need a Subsonic app, with the same username and password. The address to give it is
Navidrome's (port 4533), not Lyrathek's. To listen away from home you need HTTPS or a VPN.

Other people sign up with an invitation code, created in the Admin page.

## Troubleshooting

| What happens | What to do |
|---|---|
| The assistant's address is lost | `lyra link` shows it again (Docker: `docker compose exec lyra lyra link`) |
| “blocked by YouTube” | common on a rented server; otherwise wait a little, then run `lyra ytdlp` (Docker: `docker compose exec lyra lyra ytdlp`) |
| An added track does not show up | Navidrome and Lyrathek must read the same folder; Navidrome takes a minute to scan it |
| The app refuses to connect | give it Navidrome's address (port 4533) |
| “disk or NAS unplugged” | plug it back in, then restart the container |
| Something else | `lyra logs`, or `docker compose logs lyra`, then open an issue without pasting any password |

## Privacy

Lyrathek sends no data to the project: it only asks GitHub for the number of the latest version, if automatic
updates are on or when the administrator checks. Its pages load no font or script from other sites. The small
pictures of search results do come from YouTube and Deezer. To do its job, the server queries YouTube and YouTube Music, Shazam (the fingerprint of the sound to recognise), the sites of
the links you paste, iTunes and Deezer (title, artist, album and cover) and LRCLIB (lyrics). `LYRA_LYRICS=0` turns
lyrics off. Style recognition, if turned on, downloads its engine from PyPI and its model from Hugging Face, then
listens on your server. If you set `LYRA_LISTENBRAINZ_USER`, it reads that account's top artists from ListenBrainz; it sends
nothing but the account's name.

Statistics stay on your server. Each account sees only its own, unless it chooses to show them to the others. For the
world map, the server sends the names of the artists played, and nothing else, to MusicBrainz;
`LYRA_ARTIST_COUNTRIES=0` turns this off.

## Run it by hand

You need Python 3.11 or newer, `ffmpeg` and a Navidrome that reads the same music folder.

```sh
python3 -m venv venv
venv/bin/pip install -r requirements.txt -r requirements-ytdlp.txt
sudo mkdir -p /etc/lyra /var/lib/lyra /music     # give them to the account that runs Lyrathek
PATH=$PWD/venv/bin:$PATH venv/bin/python -m lyra
```

At first start, Lyrathek prints an address with a code. Open it in your browser (port 8095). The assistant
asks for the language, the administrator account, the music folder, downloads and the layout. It stops as soon
as the account exists, and nobody can install without the code.

To install without questions, set `LYRA_NAVIDROME_URL`, `LYRA_NAVIDROME_USER` and `LYRA_NAVIDROME_PASSWORD` in
the settings file or as environment variables. If that Navidrome is new, Lyrathek creates this administrator
account in it.

## Where things are

| What | Proxmox or Debian | Docker | By hand |
|---|---|---|---|
| Settings | `/etc/lyra/lyra.env` | `.env`, then `data/lyra.env` | `LYRA_CONFIG` variable, or `/etc/lyra/lyra.env` |
| Lyrathek's data | `/var/lib/lyra` | `data/lyra` | `LYRA_DATA_DIR`, or `/var/lib/lyra` |
| Music | `/music` | `MUSIC_DIR`, or `music` | `LYRA_MUSIC_DIR`, or `/music` |
| Nightly backups | `/var/lib/lyra/backups` | `data/lyra/backups` | `backups` in the data |
| `lyra backup` | `/var/backups/lyra` | `data/lyra/backups` | |

On Proxmox and Debian, `LYRA_MUSIC_DIR` and `LYRA_YTDLP` have no effect: the service always uses `/music` and
its own yt-dlp. Mount your folder on `/music` instead. Every setting is described, in French, in
[lyra.env.example](lyra.env.example); after a change, `lyra restart`.

## Contributing

The code is easy to change: `python dev.py` starts Lyrathek on your computer, without Navidrome. See
[CONTRIBUTING.md](CONTRIBUTING.md) and [how it is built](docs/architecture.md). Report a vulnerability in private: [SECURITY.md](SECURITY.md).

## License

Lyrathek's code is under the [MIT license](LICENSE). It uses [mutagen](https://github.com/quodlibet/mutagen),
which is under GPL-2.0-or-later: the assembled program, such as the Docker image, is therefore distributed
under the terms of the GPL. The world map comes from Natural Earth, in the public domain. The Inter and Fraunces fonts are under the SIL Open Font License, and qrcodejs is
under MIT; their texts are next to the files. Navidrome (GPL-3.0), ffmpeg and yt-dlp are separate programs. For style recognition, onnxruntime (MIT) and
the CLAP model by LAION (Apache-2.0) are only downloaded if you turn it on.
