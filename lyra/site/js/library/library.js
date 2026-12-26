/* « Écouter » : la bibliothèque de Navidrome. Une vue, c'est { k: nom, id, q } ; elle est
   gardée dans l'historique, le bouton Retour du téléphone y revient. */
import { api } from "../common/api.js";
import { $, each, esc, press } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { onReset, session } from "../common/session.js";
import { onTab } from "../common/tabs.js";
import { askFor } from "../feed/composer.js";
import { playList } from "../player/player.js";
import { clearLists, listAt, listCount, markSongs, songClick } from "./songs.js";
import { albumsHtml, VIEWS } from "./views.js";

let asked = 0, timer = null, more = null;       // more : où reprendre la liste des albums
const viewIn = state => state && state.user === session.user ? state.view : undefined;   // l'historique peut venir d'une autre personne

async function showView(v, stay) {
  clearTimeout(timer);                          // une recherche tapée juste avant ne passe pas devant
  v = v && VIEWS[v.k] ? v : { k: "home" };
  const n = ++asked, box = $("#libBody"), top = window.scrollY;
  each("[data-lib]", b => press(b, b.dataset.lib === v.k));
  $("#libBack").classList.toggle("hidden", v.k === "home");
  if (v.k !== "search") $("#libQ").value = ""; else if (document.activeElement !== $("#libQ")) $("#libQ").value = v.q;
  if (!stay) box.innerHTML = `<div class="hint">${T`Chargement…`}</div>`;
  let html;
  try {
    const p = new URLSearchParams(); if (v.id) p.set("id", v.id); if (v.q) p.set("q", v.q);
    const r = await api(`/api/music/${v.k}?${p}`);
    if (n !== asked) return;
    clearLists(); more = r.next; html = VIEWS[v.k](r, v);
  } catch (err) { if (n !== asked) return; html = `<div class="err">${esc(err.message)}</div>`; }
  box.innerHTML = html; markSongs();
  if (stay) window.scrollTo(0, top);
}
export function openView(v, replace) {
  history[replace ? "replaceState" : "pushState"]({ view: v, user: session.user }, "");
  showView(v); window.scrollTo(0, 0);
}
onTab("play", () => showView(viewIn(history.state), !!listCount()));
onReset(() => { clearTimeout(timer); asked++; $("#libBody").innerHTML = ""; $("#libQ").value = ""; });

window.addEventListener("popstate", e => { if (session.user) showView(viewIn(e.state)); });
$("#libBack").addEventListener("click", () => { if (viewIn(history.state)) history.back(); else showView(); });
each("[data-lib]", b => b.addEventListener("click", () => openView({ k: b.dataset.lib })));
$("#libMix").addEventListener("click", async () => {
  try { playList((await api("/api/music/random")).songs, 0); } catch (err) { alert(err.message); }
});
$("#libQ").addEventListener("input", () => {
  clearTimeout(timer);
  timer = setTimeout(() => {
    const q = $("#libQ").value.trim(), was = viewIn(history.state);
    openView(q ? { k: "search", q } : { k: "home" }, was && was.k === "search");
  }, 300);
});
$("#libBody").addEventListener("click", async e => {
  if (await songClick(e)) return;
  const find = name => e.target.closest(`[data-${name}]`);
  const tile = find("go"), list = find("all"), artist = find("artist-all"), next = find("albums");
  if (tile) openView({ k: tile.dataset.go, id: tile.dataset.id });
  else if (list) playList(listAt(+list.dataset.all), 0, "mix" in list.dataset);
  else if (artist) {
    artist.disabled = true;
    try { playList((await api("/api/music/artist-songs?id=" + encodeURIComponent(artist.dataset.artistAll))).songs, 0, "mix" in artist.dataset); }
    catch (err) { alert(err.message); }
    artist.disabled = false;
  } else if (next) {
    next.disabled = true;
    try {
      const r = await api("/api/music/albums?offset=" + more); more = r.next;
      $("#libBody .tiles").insertAdjacentHTML("beforeend", albumsHtml(r.albums)); next.disabled = false; if (!r.next) next.remove();
    } catch (err) { alert(err.message); next.disabled = false; }
  } else if (find("ask")) askFor($("#libQ").value.trim());
});
