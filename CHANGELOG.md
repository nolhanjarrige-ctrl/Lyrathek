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
