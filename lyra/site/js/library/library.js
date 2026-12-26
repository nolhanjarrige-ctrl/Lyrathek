/* Une page de la bibliothèque de Navidrome : un album, un artiste, une liste, une recherche.
   Une vue, c'est { k: nom, id, q } ; l'historique la garde (voir common/tabs.js). */
import { api } from "../common/api.js";
import { $, esc } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { onReset } from "../common/session.js";
import { onTab, openTab, setTitle } from "../common/tabs.js";
import { albumCard, markCards, start } from "./cards.js";
import { clearLists, markSongs, songClick } from "./songs.js";
import { TITLES, VIEWS } from "./views.js";

let asked = 0, more = null, shown = "";          // more : où reprendre la liste des albums
let searched = () => {};
export const onSearch = f => { searched = f; };    // ce qui complète la page d'une recherche
export const openView = (view, replace) => openTab("play", view, replace);

onTab("play", async (v, back) => {
  if (!v || !VIEWS[v.k]) v = { k: "albums" };
  const n = ++asked, box = $("#libBody"), title = TITLES[v.k] || "";
  shown = v.k;
  setTitle(title); if (!title) $("#barTitle").textContent = T`Bibliothèque`;
  $("#libBack").classList.toggle("hidden", v.k === "search"); $("#toAdd").innerHTML = "";
  if (v.k === "search") searched(v.q);
  if (!back) box.innerHTML = `<div class="hint">${T`Chargement…`}</div>`;
  let html;
  try {
    const p = new URLSearchParams(); if (v.id) p.set("id", v.id); if (v.q) p.set("q", v.q);
    const r = await api(`/api/music/${v.k}?${p}`);
    if (n !== asked) return;
    clearLists(); more = r.next; html = VIEWS[v.k](r, v);
  } catch (err) { if (n !== asked) return; html = `<div class="err">${esc(err.message)}</div>`; }
  box.innerHTML = html; markSongs(); markCards();
});
onReset(() => { asked++; $("#libBody").innerHTML = $("#toAdd").innerHTML = ""; clearLists(); });
$("#libBack").addEventListener("click", () => history.back());

/* Une pochette, une ligne ou un bouton de lecture, n'importe où dans la page */
document.addEventListener("click", e => {
  const find = name => e.target.closest(`[data-${name}]`);
  const go = find("go"), play = find("start"), all = find("all");
  if (play) start(play.dataset.start);
  else if (all) start(all.dataset.all, "mix" in all.dataset);
  else if (go) openView(go.dataset.id ? { k: go.dataset.go, id: go.dataset.id } : { k: go.dataset.go });
});
$("#libBody").addEventListener("click", async e => {
  if (await songClick(e)) return;
  const next = e.target.closest("[data-more-albums]");
  if (!next) return;
  next.disabled = true;
  try {
    const r = await api(`/api/music/${shown}?offset=${more}`); more = r.next;
    $("#libBody .tiles").insertAdjacentHTML("beforeend", r.albums.map(albumCard).join("")); markCards(); next.disabled = false; if (!r.next) next.remove();
  } catch (err) { alert(err.message); next.disabled = false; }
});
