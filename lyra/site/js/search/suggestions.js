/* Pendant la frappe, et dans la page de recherche : ce qui est déjà là, puis ce qu'on peut ajouter */
import { api } from "../common/api.js";
import { $, esc } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { onReset, session } from "../common/session.js";
import { openTab } from "../common/tabs.js";
import { refresh, setBusy, startPoll } from "../feed/feed.js";
import { onSearch, openView } from "../library/library.js";
import { playList } from "../player/player.js";
import { sendText } from "./bar.js";
import { addRow, askRow, foundRow, wordRow } from "./rows.js";

const input = $("#text"), box = $("#sugg");
let timer = null, asked = 0, now = null;        // now : { q, found, words, items } ; asked écarte la réponse d'une frappe dépassée

export const rows = () => box.classList.contains("hidden") ? [] : [...box.querySelectorAll("[role=option]")];
function open(on) {
  box.classList.toggle("hidden", !on); input.setAttribute("aria-expanded", String(on)); input.removeAttribute("aria-activedescendant");
}
/* Met une ligne en valeur, avec les flèches : le curseur reste dans la barre */
export function point(k) {
  rows().forEach((r, i) => {
    r.classList.toggle("on", i === k); r.setAttribute("aria-selected", String(i === k));
    if (i === k) { input.setAttribute("aria-activedescendant", r.id); r.scrollIntoView({ block: "nearest" }); }
  });
}
export function hideSuggestions() { clearTimeout(timer); asked++; open(false); }

export function suggestSoon() {
  clearTimeout(timer);
  const q = input.value.trim();
  if (q.length < 2 || /https?:\/\//i.test(q)) { hideSuggestions(); return; }
  timer = setTimeout(suggest, 250, q);
}
/* Les deux réponses arrivent chacune à son rythme : la bibliothèque d'abord, en général */
function look(q, draw) {
  const got = { q, found: [], words: [], items: [], waiting: 2 };
  const ask = (path, keep) => api(path + encodeURIComponent(q)).then(keep, () => {}).then(() => { got.waiting--; draw(got); });
  ask("/api/music/search?q=", r => {
    got.found = [...r.artists.slice(0, 1).map(a => ({ kind: "artist", id: a.id, title: a.name, cover: a.cover })), ...r.songs.slice(0, 3).map(s => ({ kind: "song", song: s, ...s })),
      ...r.albums.slice(0, 1).map(a => ({ kind: "album", id: a.id, title: a.name, artist: a.artist, cover: a.cover }))];
  });
  ask("/api/suggest?q=", r => { got.words = r.words; got.items = r.items; });
  return got;
}
export function suggest(q) {
  const n = ++asked;
  look(q, got => { if (n === asked && input.value.trim() === q) { now = got; draw(); } });
}
function draw() {
  const { q, found, words, items } = now; let k = 0;
  const attrs = () => `role="option" id="sugg${k++}" aria-selected="false" tabindex="-1"`, title = text => `<div class="cap">${text}</div>`;
  box.innerHTML = (found.length ? title(T`Dans ta musique`) + found.map((x, n) => foundRow(x, n, q, attrs())).join("") : words.slice(0, 3).map((w, n) => wordRow(w, n, q, attrs())).join(""))
    + (items.length ? title(T`À ajouter`) + items.map((it, n) => addRow(it, n, q, attrs())).join("") : "") + askRow(q, attrs());
  open(true);
}

async function click(e, from, redraw) {
  const hit = name => e.target.closest(`[data-${name}]`), found = hit("found"), add = hit("add-n"), word = hit("word"), follow = hit("sfollow");
  if (!from) return;
  if (hit("ask")) sendText(from.q);
  else if (word) { input.value = from.words[+word.dataset.word]; input.focus(); suggest(input.value); }
  else if (found) {
    const x = from.found[+found.dataset.found];
    hideSuggestions();
    if (x.kind === "song") playList([x.song], 0); else openView({ k: x.kind, id: x.id });
  } else if (follow) followArtist(from.items[+follow.dataset.sfollow], redraw);
  else if (add) {
    const it = from.items[+add.dataset.addN];
    if (it.asked) return;
    try { await api("/api/pick", { body: it }); setBusy(); } catch (err) { alert(err.message); return; }
    it.asked = true; refresh(true); startPoll();
    if (it.type === "artist") { hideSuggestions(); openTab("feed"); } else redraw();      // sa fiche arrive dans « Demandes »
  }
}
async function followArtist(it, redraw) {
  if (it.follow) return;
  try { await api("/api/artists/follow", { body: { browseId: it.browseId, name: it.name, cover: it.cover, cap: 25 } }); it.follow = "1"; setBusy(); redraw(); refresh(true); startPoll(); }
  catch (err) { alert(err.message); }
}
box.addEventListener("mousedown", e => e.preventDefault());        // garder le clavier ouvert
box.addEventListener("click", e => click(e, now, () => { if (rows().length) draw(); }));
input.addEventListener("blur", () => setTimeout(() => { if (document.activeElement !== input) open(false); }, 150));
input.addEventListener("focus", () => { if (now && input.value.trim() === now.q) draw(); });

/* La page de recherche : « À ajouter », sous ce qui est déjà là */
let page = null;
const drawPage = () => { $("#toAdd").innerHTML = `<h2>${T`À ajouter`}</h2><div class="found">${page.items.map((it, n) => addRow(it, n, page.q)).join("")}${askRow(page.q)}</div>`; };
onSearch(q => {
  const id = session.id;
  input.value = q; page = { q, items: [], words: [] }; const mine = page; drawPage();
  api("/api/suggest?q=" + encodeURIComponent(q)).then(r => { if (page === mine && id === session.id) { page.items = r.items; drawPage(); } }, () => {});
});
$("#toAdd").addEventListener("click", e => click(e, page, drawPage));
onReset(() => { hideSuggestions(); now = page = null; box.innerHTML = ""; });
