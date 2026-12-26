# 0.8.0

Lyrathek can recognise the style of a sound, to find remixes better. Off at first: Admin, “Style of unknown sounds”.

- When Shazam finds nothing, Lyrathek listens for Brazilian funk, phonk, house, techno, hardstyle, drum and bass,
  dubstep, reggaeton or afrobeats, and looks for that kind of remix first. As before, it then compares the sounds
  and keeps only the version that is really the same. If you already gave a style in your hint, it follows you.
- It all happens on your server, with the CLAP model: no account, no key, and no sound is sent anywhere. Turning it
  on downloads about 100 MB (200 MB on disk). Listening takes a few seconds and 400 MB of free memory; when there is
  not enough, Lyrathek searches without it. Turning it off deletes everything.
- It is a clue, not a certainty: it can be wrong between close styles. It never writes the genre of your songs.

Lyrathek sait reconnaître le style d'un son, pour mieux trouver les remix. Coupé au départ : Admin, « Style des sons
inconnus ».

- Quand Shazam ne trouve pas, Lyrathek écoute s'il s'agit de funk brésilien, de phonk, de house, de techno, de
  hardstyle, de drum and bass, de dubstep, de reggaeton ou d'afrobeats, et cherche d'abord ce genre de remix. Comme
  avant, il compare ensuite les sons et ne garde que la version qui est vraiment la même. Si ton indice donne déjà
  un style, c'est lui qui compte.
- Tout se passe sur ton serveur, avec le modèle CLAP : ni compte, ni clé, et aucun son n'est envoyé. L'activer
  télécharge environ 100 Mo (200 Mo sur le disque). Une écoute prend quelques secondes et 400 Mo de mémoire libre ;
  s'il en manque, Lyrathek cherche sans. Le couper efface tout.
- C'est un indice, pas une certitude : il peut confondre des styles proches. Il n'écrit jamais le genre de tes
  morceaux.

# 0.7.0

Finds remixes, funk, and slowed or sped-up versions that Shazam doesn't know:

- When a TikTok, Reel or Short isn't recognised, Lyrathek searches YouTube and SoundCloud with the words it has
  (name of the sound, caption, hashtags), listens to the results and keeps the one that really has the same sound.
- When Shazam says the clip is sped up or slowed down, Lyrathek looks for that version first. It takes the original
  only if it doesn't find it.
- Still nothing? It asks for a hint: the DJ, some lyrics, “funk”… and compares again with your clip, without
  sending it a second time.
- On a medium-width screen, the names of the songs to choose from are no longer cut into pieces.

The comparison is made on your server: no account, no key, no extra service. It works on the sound of a link or a file.
Music recorded with the microphone in a room, or covered by a voice, is often too altered for it. To compare,
Lyrathek downloads up to 11 results in low quality, then deletes them; `LYRA_COMPARE=0` turns this off.

Complete tags, and songs that can always be removed:

- Titles are cleaned: “NOMAD - Titan (Official Video) [4K]” becomes “Titan”. Remix, live, slowed and feat. stay.
- Each song gets its date, genre, track number, ISRC and album artist, from iTunes and Deezer, only when they know
  this exact version. Each artist of a duet is known by name, and the song is filed under the artist of the album.
- Covers are also written in M4A, FLAC, OGG and OPUS files. The tags are read again after writing. A file you send
  keeps its own tags: only what is missing is added.
- “Remove” recognises a song by its sound: it finds it even if the file was renamed, moved and tagged again since.
  Songs already added are learned at night, a few hundred at a time, without changing the files.
- For the songs you already have: Admin, Library, “Repair tags”. Lyrathek shows every change before writing it, you
  untick what you don't want, and you can undo. Files keep their name and place, so Navidrome keeps your favourites,
  play counts and playlists.

Retrouve les remix, le funk et les versions ralenties ou accélérées que Shazam ne connaît pas :

- Quand un TikTok, un Reel ou un Short n'est pas reconnu, Lyrathek cherche sur YouTube et SoundCloud avec les mots
  qu'il a (nom du son, légende, hashtags), écoute les résultats et garde celui qui a vraiment le même son.
- Quand Shazam dit que l'extrait est accéléré ou ralenti, Lyrathek cherche d'abord cette version. Il ne prend
  l'original que s'il ne la trouve pas.
- Toujours rien ? Il demande un indice : le DJ, des paroles, « funk »… et compare de nouveau avec ton extrait, sans
  que tu le renvoies.
- Sur un écran de largeur moyenne, les noms des morceaux à choisir ne sont plus coupés en petits bouts.

La comparaison se fait sur ton serveur : ni compte, ni clé, ni service en plus. Elle marche avec le son d'un lien ou
d'un fichier. Une musique enregistrée au micro dans une pièce, ou couverte par une voix, est souvent trop abîmée.
Pour comparer, Lyrathek télécharge jusqu'à 11 résultats en basse qualité, puis les efface ; `LYRA_COMPARE=0` l'arrête.

Des tags complets, et des morceaux qu'on peut toujours retirer :

- Les titres sont nettoyés : « NOMAD - Titan (Official Video) [4K] » devient « Titan ». Remix, live, slowed et feat.
  restent.
- Chaque morceau reçoit sa date, son genre, son numéro de piste, son ISRC et l'artiste de l'album, d'après iTunes et
  Deezer, seulement quand ils connaissent cette version exacte. Chaque artiste d'un duo est connu par son nom, et le
  morceau est rangé chez l'artiste de l'album.
- La pochette est aussi écrite dans les fichiers M4A, FLAC, OGG et OPUS. Les tags sont relus après l'écriture. Un
  fichier envoyé garde ses tags : seul ce qui manque est ajouté.
- « Retirer » reconnaît un morceau à son son : il le trouve même si le fichier a été renommé, déplacé et retagué
  depuis. Les morceaux déjà ajoutés sont appris la nuit, quelques centaines à la fois, sans toucher aux fichiers.
- Pour les morceaux que tu as déjà : Admin, Bibliothèque, « Réparer les tags ». Lyrathek montre chaque changement
  avant de l'écrire, tu décoches ce que tu ne veux pas, et tu peux annuler. Les fichiers gardent leur nom et leur
  place : Navidrome garde donc tes favoris, tes écoutes et tes playlists.

# 0.6.0

A new interface, laid out like a music app:

- A home page with large covers: shortcuts, playlists made for you, latest songs, your artists. A cover plays
  without being opened.
- One bar at the top of every page. It searches the music you have (“Listen”) and what you can add (“Add”). A link
  pasted there is sent when you press Enter; a name shows the results first.
- Your library is always on the left: favourites, playlists, artists, albums. The player stays at the bottom.
- “Requests” gathers the questions to answer, the work in progress with its progress bar, and what arrived today.
  The steps of the work no longer pile up there. The number of questions shows on every page.
- My songs, Statistics, Admin, Display, Language and Help are in the menu of your icon, at the top right.
- On a phone: Home, Search, Library and Requests at the bottom, with the player just above.
- The Back button returns to the previous page, where you left it.

Nothing to do when updating. The covers Lyrathek makes for playlists are redrawn once with its full name.

Une nouvelle interface, disposée comme une application de musique :

- Un accueil en grandes pochettes : raccourcis, playlists faites pour toi, derniers ajouts, tes artistes. Une
  pochette se joue sans l'ouvrir.
- Une seule barre en haut de chaque page. Elle cherche dans la musique déjà là (« Écouter ») et dans ce qu'on peut
  ajouter (« Ajouter »). Un lien collé là part avec Entrée ; un nom montre d'abord les résultats.
- Ta bibliothèque est toujours à gauche : favoris, playlists, artistes, albums. Le lecteur reste en bas.
- « Demandes » réunit les questions à trancher, le travail en cours avec sa progression, et ce qui est arrivé
  aujourd'hui. Les étapes du travail ne s'y empilent plus. Le nombre de questions se voit sur toutes les pages.
- Mes ajouts, Statistiques, Admin, Affichage, Langue et Aide sont dans le menu de ton icône, en haut à droite.
- Sur téléphone : Accueil, Rechercher, Bibliothèque et Demandes en bas, le lecteur juste au-dessus.
- Le bouton Retour ramène à la page d'avant, là où tu l'avais laissée.

Rien à faire pour la mise à jour. Les pochettes que Lyrathek dessine pour les playlists sont refaites une fois,
avec son nom complet.

# 0.5.0

The whole code was reviewed and about 80 defects fixed. The main ones:

- “Remove” and the clean-up of discoveries can no longer take another song with a similar title, and keep any song
  someone plays, likes or has in a playlist.
- An update that fails or is cut off puts everything back, requests included. A restore that fails too.
- Requests waiting in the queue survive a restart.
- Signing out leaves nothing on the page for the next person. Accounts removed in Navidrome lose their access.
- Sign-in attempts are really limited, and links to local addresses are refused.
- Accounts with a capital letter in Navidrome, titles with “ - ” or in capitals, “Shuffle”, playback errors.
- The page works with the keyboard alone and on very narrow screens.

For developers: the code is split into small files, with a guide ([CONTRIBUTING.md](CONTRIBUTING.md)), a map of
the code, and `python dev.py` to try a change without Navidrome.

To know when updating:

- “Share to Lyrathek” now fills the box; press Send to confirm.
- If Cloudflare is in front of another proxy (nginx, Caddy…), set `LYRA_CLOUDFLARE=1`. Nothing to do for a tunnel
  connected directly to Lyrathek.
- A name in `LYRA_ADMINS` can no longer be taken with an invitation code: create that account in Navidrome.
- With Docker, run `git pull`, then `docker compose up -d` with your usual files, to get the new updater. It is
  simpler to write those files once in `.env` (`COMPOSE_FILE`, see the README).

Tout le code a été relu et environ 80 défauts corrigés. Les principaux :

- « Retirer » et le ménage des découvertes ne peuvent plus prendre un autre morceau au titre proche, et gardent
  tout morceau que quelqu'un écoute, aime ou a dans une playlist.
- Une mise à jour qui échoue ou qui est coupée remet tout en place, demandes comprises. Une restauration aussi.
- Les demandes qui attendent dans la file survivent à un redémarrage.
- Se déconnecter ne laisse rien sur la page pour la personne suivante. Un compte supprimé dans Navidrome perd son
  accès.
- Les essais de connexion sont vraiment limités, et les liens vers des adresses locales sont refusés.
- Comptes avec une majuscule dans Navidrome, titres avec « - » ou en majuscules, « Mélanger », erreurs de lecture.
- La page marche au clavier seul et sur les écrans très étroits.

Pour les développeurs : le code est découpé en petits fichiers, avec un guide
([CONTRIBUTING.fr.md](CONTRIBUTING.fr.md)), un plan du code, et `python dev.py` pour essayer un changement sans
Navidrome.

À savoir en mettant à jour :

- « Partager vers Lyrathek » remplit maintenant la case ; il faut appuyer sur Envoyer.
- Si Cloudflare est devant un autre proxy (nginx, Caddy…), mettre `LYRA_CLOUDFLARE=1`. Rien à faire pour un tunnel
  branché directement sur Lyrathek.
- Un nom de `LYRA_ADMINS` ne peut plus être pris avec un code d'invitation : créer ce compte dans Navidrome.
- Avec Docker, lancer `git pull`, puis `docker compose up -d` avec les fichiers habituels, pour avoir le nouveau
  programme de mise à jour. Le plus simple est d'écrire ces fichiers une fois dans `.env` (`COMPOSE_FILE`, voir le
  README).

# 0.4.1

On a large screen, every page now uses the whole width, with more columns instead of empty margins. The last emojis
on the buttons and in the messages are gone.

Sur un grand écran, chaque page utilise maintenant toute la largeur, avec plus de colonnes au lieu de marges vides.
Les derniers émojis des boutons et des messages ont disparu.

# 0.4.0

A new, plainer interface: one dark background, one set of icons, no more emojis. The menu is on the left on a
computer and at the bottom on a phone. On a computer, the player bar has the progress, the volume and the queue.
The Admin page is sorted into Accounts, Server and Library. Nothing changes in the settings or the data.

Une nouvelle interface, plus sobre : un seul fond sombre, une seule famille d'icônes, plus d'émojis. Le menu est à
gauche sur ordinateur et en bas sur téléphone. Sur ordinateur, la barre du lecteur a l'avancement, le volume et la
file de lecture. La page Admin est rangée en Comptes, Serveur et Bibliothèque. Les réglages et les données ne
changent pas.

# 0.3.2

A version that has just been published is offered only once its files are ready.

Une version tout juste publiée n'est proposée qu'une fois ses fichiers prêts.

# 0.3.1

YouTube previews and downloads that failed with "Requested format is not available": yt-dlp now chooses for itself
how to talk to YouTube, instead of a list that had grown old. The map no longer stops for ten minutes each time
MusicBrainz is busy.

Les extraits et téléchargements YouTube qui échouaient avec « Requested format is not available » : yt-dlp choisit
maintenant lui-même comment parler à YouTube, au lieu d'une liste devenue trop vieille. La carte ne s'arrête plus
dix minutes chaque fois que MusicBrainz est occupé.

# 0.3.0

Listening statistics, in a new Stats tab: top artists, songs and albums, world map of the artists, plays over
time, listening hours, a review of each year, similar tastes. They count what is played on the site and in the
apps, and stay private unless the account shows them. The administrator can correct an artist's country.
On Proxmox, the `lyra` command now works right after `pct enter`.

Les statistiques d'écoute, dans un nouvel onglet Stats : artistes, morceaux et albums les plus écoutés, carte du
monde des artistes, écoutes au fil du temps, heures d'écoute, bilan de chaque année, goûts proches. Elles
comptent ce qui est joué sur le site et dans les applications, et restent privées tant que le compte ne les
montre pas. L'administrateur peut corriger le pays d'un artiste. Sur Proxmox, la commande `lyra` marche
maintenant dès `pct enter`.

# 0.2.0

A player in the Listen tab: library, search, playlists, favourites, queue, shuffle and repeat. Automatic updates,
off at first, to turn on in the Admin tab; with Docker, add `compose.maj-auto.yaml`.

Un lecteur dans l'onglet Écouter : bibliothèque, recherche, playlists, favoris, file de lecture, lecture aléatoire
et répétition. Des mises à jour automatiques, coupées au départ, à activer dans l'onglet Admin ; avec Docker,
ajouter `compose.maj-auto.yaml`.

# 0.1.0

First version. Request by title, link or sound; tags, covers and lyrics; playlists, artists to follow and
weekly discoveries; accounts by invitation; simple and full layouts; English and French. Installs on Proxmox
or with Docker, with its own Navidrome or yours. Backups, updates and rollback.

Première version. Demandes par titre, lien ou son ; tags, pochettes et paroles ; playlists, artistes suivis et
découvertes de la semaine ; comptes sur invitation ; présentation simple ou complète ; français et anglais.
S'installe sur Proxmox ou avec Docker, avec son propre Navidrome ou le vôtre. Sauvegardes, mises à jour et
retour arrière.
