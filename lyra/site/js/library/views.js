/* Le HTML de chaque vue de la bibliothèque, d'après la réponse de /api/music/<vue> */
import { coverHtml } from "../common/covers.js";
import { $, esc } from "../common/dom.js";
import { mmss } from "../common/format.js";
import { T } from "../common/i18n.js";
import { icon, plainName, PLAY } from "../common/icons.js";
import { session } from "../common/session.js";
import { listCount, songsHtml } from "./songs.js";

const playBtns = l => `<div class="acts2"><button class="btn small" data-all="${l}">${PLAY}${T`Tout écouter`}</button>
  <button class="btn ghost small" data-all="${l}" data-mix>${icon("shuffle")}${T`Mélanger`}</button></div>`;
const tile = (k, id, name, sub, cover, fallback) => `<button class="tile" data-go="${k}" data-id="${esc(id)}">${coverHtml(cover, 300, fallback)}<b>${esc(name)}</b><span>${esc(sub)}</span></button>`;
export const albumsHtml = l => l.map(a => tile("album", a.id, a.name, a.artist + (a.year ? " · " + a.year : ""), a.cover, "disc")).join("");
const artistsHtml = l => l.map(a => tile("artist", a.id, a.name, T`${a.albums} album(s)`, a.cover, "user")).join("");
const part = (title, inside, cls = "tiles") => inside ? `<h3>${title}</h3><div class="${cls}">${inside}</div>` : "";
const headHtml = (cover, title, sub, fallback) => `<div class="libhead">${coverHtml(cover, 300, fallback)}<div><h2>${esc(title)}</h2><div class="hint">${sub}</div></div></div>`;
const tracks = l => T`${l.length} morceau(x)` + " · " + mmss(l.reduce((a, s) => a + s.duration, 0));
export const VIEWS = {
  home: r => (r.newest.length || r.playlists.length ? "" : `<div class="hint">${T`Ta bibliothèque est vide : demande ta première musique !`}</div>`)
    + part(T`Playlists`, r.playlists.map(p => tile("playlist", p.id, plainName(p.name), T`${p.count} titre(s)` + (p.owner && p.owner !== session.user ? " · " + p.owner : ""), p.cover, "list")).join(""), "tiles line")
    + part(T`Réécouter`, albumsHtml(r.recent), "tiles line") + part(T`Derniers arrivés`, albumsHtml(r.newest)),
  albums: r => `<div class="tiles">${albumsHtml(r.albums)}</div>${r.next ? `<button class="btn ghost small wide mt12" data-albums>${T`Voir la suite`}</button>` : ""}`,
  artists: r => `<div class="tiles">${artistsHtml(r.artists)}</div>`,
  album: r => headHtml(r.album.cover, r.album.name, `${r.album.artistId ? `<button class="link flush" data-go="artist" data-id="${esc(r.album.artistId)}">${esc(r.album.artist)}</button>` : esc(r.album.artist)}${r.album.year ? " · " + r.album.year : ""}<br>${tracks(r.songs)}`, "disc")
    + playBtns(listCount()) + songsHtml(r.songs),
  artist: (r, v) => headHtml(r.artist.cover, r.artist.name, T`${r.albums.length} album(s)`, "user")
    + `<div class="acts2"><button class="btn small" data-artist-all="${esc(v.id)}">${PLAY}${T`Tout écouter`}</button><button class="btn ghost small" data-artist-all="${esc(v.id)}" data-mix>${icon("shuffle")}${T`Mélanger`}</button></div><div class="tiles">${albumsHtml(r.albums)}</div>`,
  playlist: r => headHtml(r.cover, plainName(r.name), tracks(r.songs), "list") + playBtns(listCount()) + songsHtml(r.songs),
  starred: r => (r.songs.length ? playBtns(listCount()) + songsHtml(r.songs) : `<div class="hint">${T`Touche le cœur à côté d'un morceau : il arrive ici, et dans les favoris de ton application.`}</div>`),
  search: r => r.songs.length + r.albums.length + r.artists.length
    ? part(T`Artistes`, artistsHtml(r.artists), "tiles line") + part(T`Albums`, albumsHtml(r.albums), "tiles line") + part(T`Morceaux`, r.songs.length ? songsHtml(r.songs) : "", "")
    : `<div class="hint">${T`Rien dans la bibliothèque.`}</div><button class="btn small mt10" data-ask>${T`Demander « ${esc($("#libQ").value.trim())} »`}</button>`,
};
