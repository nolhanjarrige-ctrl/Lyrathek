/* Le HTML de chaque vue de la bibliothèque, d'après la réponse de /api/music/<vue> */
import { coverHtml } from "../common/covers.js";
import { esc } from "../common/dom.js";
import { albums, mmss, titles } from "../common/format.js";
import { T } from "../common/i18n.js";
import { icon, plainName, PLAY } from "../common/icons.js";
import { albumCard, artistCard, playlistCard, sourceOf } from "./cards.js";
import { songsHtml } from "./songs.js";

/* « Tout écouter » et « Mélanger » pour ce que montre la vue */
const playBtns = v => `<div class="acts2"><button class="btn" data-all="${esc(sourceOf(v))}">${PLAY}${T`Tout écouter`}</button>
  <button class="btn ghost" data-all="${esc(sourceOf(v))}" data-mix>${icon("shuffle")}${T`Mélanger`}</button></div>`;
const grid = (cards, more) => `<div class="tiles">${cards.join("")}</div>${more ? `<button class="btn ghost small wide mt12" data-more-albums>${T`Voir la suite`}</button>` : ""}`;
const part = (title, cards) => cards.length ? `<section class="row1 mt24"><header><h2>${title}</h2></header><div class="cards1">${cards.join("")}</div></section>` : "";
const headHtml = (cover, title, sub, fallback, v) => `<div class="libhead ${v.k}">${coverHtml(cover, 600, fallback)}<div><h1>${esc(title)}</h1><div class="hint">${sub}</div>${playBtns(v)}</div></div>`;
const tracks = l => titles(l.length) + " · " + mmss(l.reduce((a, s) => a + s.duration, 0));
const none = text => `<div class="hint">${text}</div>`;

/* Les vues qui portent leur propre titre n'en ont pas ici */
export const TITLES = { albums: T`Albums`, newest: T`Derniers ajouts`, artists: T`Artistes`, playlists: T`Playlists`, starred: T`Favoris`, search: T`Recherche` };
export const VIEWS = {
  playlists: r => r.playlists.length ? grid(r.playlists.map(playlistCard)) : none(T`Pas encore de playlist.`),
  albums: r => grid(r.albums.map(albumCard), r.next),
  newest: r => grid(r.albums.map(albumCard), r.next),
  artists: r => grid(r.artists.map(artistCard)),
  album: (r, v) => headHtml(r.album.cover, r.album.name, `${r.album.artistId ? `<button class="link flush" data-go="artist" data-id="${esc(r.album.artistId)}">${esc(r.album.artist)}</button>` : esc(r.album.artist)}${r.album.year ? " · " + r.album.year : ""}<br>${tracks(r.songs)}`, "disc", v)
    + songsHtml(r.songs, sourceOf(v)),
  artist: (r, v) => headHtml(r.artist.cover, r.artist.name, albums(r.albums.length), "user", v) + grid(r.albums.map(albumCard)),
  playlist: (r, v) => headHtml(r.cover, plainName(r.name), tracks(r.songs), "list", v) + songsHtml(r.songs, sourceOf(v)),
  starred: (r, v) => r.songs.length ? playBtns(v) + songsHtml(r.songs, sourceOf(v))
    : none(T`Touche le cœur à côté d'un morceau : il arrive ici, et dans les favoris de ton application.`),
  search: (r, v) => `<p class="hint mt0">${T`« ${esc(v.q)} » dans ta musique`}</p>`
    + (r.songs.length + r.albums.length + r.artists.length
      ? (r.songs.length ? songsHtml(r.songs.slice(0, 12)) : "") + part(T`Albums`, r.albums.map(albumCard)) + part(T`Artistes`, r.artists.map(artistCard))
      : none(T`Rien dans la bibliothèque.`)),
};
