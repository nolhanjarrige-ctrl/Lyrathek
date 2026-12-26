/* Ce qui se joue d'un appui : un album, une playlist, un artiste ou les favoris. Partout,
   « source » le désigne, par exemple « album:al1 » : c'est aussi ce que retient le lecteur. */
import { api } from "../common/api.js";
import { coverHtml } from "../common/covers.js";
import { each, esc } from "../common/dom.js";
import { albums, titles } from "../common/format.js";
import { T } from "../common/i18n.js";
import { PAUSE, PLAY, plainName } from "../common/icons.js";
import { session } from "../common/session.js";
import { audio, current, playList, queue, toggle } from "../player/player.js";

const LOOK = { album: "disc", artist: "user", playlist: "list", starred: "heart" };    // l'icône sans pochette
export const sourceOf = view => view.id ? `${view.k}:${view.id}` : view.k;

const goAttrs = (k, id) => `data-go="${k}" data-id="${esc(id ?? "")}"`;
const playBtn = (k, id, name) => `<button class="pb" data-start="${esc(sourceOf({ k, id }))}" data-name="${esc(name)}" aria-label="${T`Écouter ${esc(name)}`}">${PLAY}</button>`;
const box = (cls, k, id, inside) => `<div class="${cls} ${k}" data-src="${esc(sourceOf({ k, id }))}">${inside}</div>`;

/* Une grande pochette, son nom et une ligne en dessous */
export const cardHtml = (k, id, name, sub, cover) => box("card2", k, id,
  `<button class="tile" ${goAttrs(k, id)}>${coverHtml(cover, 300, LOOK[k])}<b>${esc(name)}</b><span>${esc(sub)}</span></button>${playBtn(k, id, name)}`);
/* Un raccourci de l'accueil */
export const quickHtml = (k, id, name, cover) => box("quick1", k, id,
  `<button class="q" ${goAttrs(k, id)}>${coverHtml(cover, 300, LOOK[k])}<b>${esc(name)}</b></button>${playBtn(k, id, name)}`);
/* Une ligne du panneau de gauche */
export const lineHtml = (k, id, name, sub, cover) => box("line", k, id,
  `<button class="spick" ${goAttrs(k, id)}>${coverHtml(cover, 96, LOOK[k])}<span class="tx"><b>${esc(name)}</b><span>${esc(sub)}</span></span></button>`);

/* Les mêmes, d'après ce que renvoie /api/music/… ; html est l'une des trois fonctions du dessus */
const people = p => p.owner && p.owner !== session.user ? " · " + p.owner : "";
export const albumCard = a => cardHtml("album", a.id, a.name, a.artist + (a.year ? " · " + a.year : ""), a.cover);
export const artistCard = a => cardHtml("artist", a.id, a.name, albums(a.albums), a.cover);
export const playlistCard = p => cardHtml("playlist", p.id, plainName(p.name), titles(p.count) + people(p), p.cover);
export const albumLine = a => lineHtml("album", a.id, a.name, T`Album · ${a.artist}`, a.cover);
export const artistLine = a => lineHtml("artist", a.id, a.name, T`Artiste`, a.cover);
export const playlistLine = p => lineHtml("playlist", p.id, plainName(p.name), T`Playlist · ${titles(p.count)}` + people(p), p.cover);

export async function songsOf(source) {
  const [k, ...id] = source.split(":");
  return (await api(`/api/music/${k === "artist" ? "artist-songs" : k}?id=${encodeURIComponent(id.join(":"))}`)).songs;
}
/* Lance, ou met en pause si c'est déjà ce qui joue */
export async function start(source, mixed) {
  if (!mixed && queue.source === source && current()) { toggle(); return; }
  try { playList(await songsOf(source), 0, mixed, source); } catch (err) { alert(err.message); }
}

/* En doré : ce qui joue */
export function markCards() {
  const on = !audio.paused;
  each("[data-src]", x => x.classList.toggle("on", !!current() && x.dataset.src === queue.source));
  each("[data-start]", b => {
    const playing = on && b.dataset.start === queue.source;
    b.innerHTML = playing ? PAUSE : PLAY; b.classList.toggle("now", playing);
    b.setAttribute("aria-label", playing ? T`Pause` : T`Écouter ${b.dataset.name}`);
  });
}
for (const e of ["track", "play", "pause"]) audio.addEventListener(e, markCards);
