/* Une ligne de morceau, partout où il y en a : bibliothèque et file de lecture */
import { api } from "../common/api.js";
import { coverHtml } from "../common/covers.js";
import { each, esc } from "../common/dom.js";
import { mmss } from "../common/format.js";
import { T } from "../common/i18n.js";
import { icon } from "../common/icons.js";
import { onReset } from "../common/session.js";
import { current, enqueue, playAt, playList, queue, tell, toggle } from "../player/player.js";

/* Les listes affichées : une ligne porte le numéro de sa liste (data-l, « q » pour la file)
   et sa place dedans (data-n). */
let lists = [], from = [];                       // from : d'où vient chaque liste, voir cards.js
export const clearLists = () => { lists = []; from = []; };
export const listAt = l => lists[l] || [];
export const sourceAt = l => from[l] || "";
export const listCount = () => lists.length;
onReset(clearLists);

const starLabel = s => s.star ? T`Retirer des favoris` : T`Ajouter aux favoris`;
const starHtml = s => `<button class="sbtn${s.star ? " lit" : ""}" data-star aria-label="${starLabel(s)}">${icon("heart")}</button>`;
export function drawStar(button, s) { button.classList.toggle("lit", !!s.star); button.setAttribute("aria-label", starLabel(s)); }
export const songHtml = (s, l, n) => `<div class="song" data-id="${esc(s.id)}" data-l="${l}" data-n="${n}">
  <button class="spick" data-song>${coverHtml(s.cover, 96)}<span class="tx"><b>${esc(s.title)}</b><span>${esc(s.artist)}</span></span></button>
  <span class="hint dur">${mmss(s.duration)}</span>${starHtml(s)}${l === "q" ? "" : `<button class="sbtn" data-add aria-label="${T`Ajouter à la file de lecture`}">${icon("plus")}</button>`}</div>`;
export function songsHtml(songs, source = "") {
  if (!songs.length) return `<div class="hint">${T`Aucun morceau ici.`}</div>`;
  const l = lists.push(songs) - 1; from[l] = source;
  return `<div class="list">${songs.map((s, n) => songHtml(s, l, n)).join("")}</div>`;
}
/* Met en valeur le morceau en cours */
export function markSongs() {
  const id = (current() || {}).id;
  each(".song", x => x.classList.toggle("on", x.dataset.id === id));
}

function showStar(s, on) {
  s.star = on;
  for (const x of [...queue.list, ...lists.flat()]) if (x.id === s.id) x.star = on;
  each(".song", x => { if (x.dataset.id === s.id) drawStar(x.querySelector("[data-star]"), s); });
  if (current() && current().id === s.id) tell("star");
}
export async function setStar(s, on) {
  showStar(s, on);
  try { await api("/api/music/star", { body: { id: s.id, on } }); }
  catch (err) { alert(err.message); if (s.star === on) showStar(s, !on); }
}

/* Un clic dans une liste ; faux si ce n'était pas sur un morceau */
export async function songClick(e) {
  const row = e.target.closest(".song");
  if (!row) return false;
  const inQueue = row.dataset.l === "q", list = inQueue ? queue.list : listAt(+row.dataset.l), n = +row.dataset.n, s = list[n];
  const add = e.target.closest("[data-add]");
  if (e.target.closest("[data-star]")) setStar(s, !s.star);
  else if (add) {
    if (!current()) playList([s], 0); else enqueue(s);
    add.innerHTML = icon("check"); setTimeout(() => add.innerHTML = icon("plus"), 1200);
  } else if (inQueue) playAt(n);
  else if (current() && current().id === s.id) toggle();
  else playList(list, n, false, sourceAt(+row.dataset.l));
  return true;
}
/* Un morceau montré ailleurs (Mes ajouts) */
export async function playOne(id) {
  try { playList((await api("/api/music/song?id=" + encodeURIComponent(id))).songs, 0); } catch (err) { alert(err.message); }
}
