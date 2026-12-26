/* Les réponses aux questions de « Demandes » : chaque bouton du fil et ce qu'il envoie */
import { api } from "../common/api.js";
import { $ } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { albumsShown, expanded, pickedTracks } from "./artist.js";
import { refresh, setBusy, startPoll } from "./feed.js";
import { stopPreview, togglePreview } from "./preview.js";

/* Le bouton attend la réponse du serveur ; faux si elle est mauvaise */
async function send(button, path, body) {
  let ok = true;
  button.disabled = true;
  try { await api(path, { body }); setBusy(); }
  catch (err) { alert(err.message); button.disabled = false; ok = false; }
  refresh(true); startPoll();
  return ok;
}
/* data-… du bouton -> ce qu'il fait */
const ACTIONS = {
  play: b => togglePreview(b.dataset.id, b.dataset.play),
  view: b => { albumsShown[b.dataset.view === "albums" ? "add" : "delete"](b.dataset.id); stopPreview(); refresh(true); },
  more: b => { expanded.add(b.dataset.more); refresh(true); },
  album: async b => { if (await send(b, "/api/artist", { id: b.dataset.id, mode: "album", k: +b.dataset.album })) b.disabled = false; },
  artalt: b => { stopPreview(); send(b, "/api/artist", { id: b.dataset.id, mode: "alt", k: +b.dataset.artalt }); },
  follow: b => send(b, "/api/artists/follow", { id: b.dataset.follow, cap: +(document.querySelector(`[data-capfor="${b.dataset.follow}"]`) || {}).value || 0 }),
  artist: async b => {
    const id = b.dataset.id, mode = b.dataset.artist;
    if (mode === "all" && !confirm(T`Télécharger tous les morceaux de cet artiste qui ne sont pas encore dans Lyrathek ?`)) return;
    stopPreview();
    if (await send(b, "/api/artist", { id, mode, picks: [...(pickedTracks.get(id) || [])] })) pickedTracks.delete(id);
  },
  act: b => { stopPreview(); send(b, "/api/action", { id: b.dataset.id, data: b.dataset.act }); },
  fixgo: async b => {
    const inp = document.querySelector(`[data-fix="${b.dataset.fixgo}"]`);
    if (!inp.value.trim()) inp.focus();
    else if (await send(b, "/api/correct", { id: b.dataset.fixgo, text: inp.value.trim() })) { inp.blur(); refresh(true); }
  },
};
$("#feed").addEventListener("click", e => {
  const b = e.target.closest("button"), name = b && Object.keys(ACTIONS).find(x => x in b.dataset);
  if (name) ACTIONS[name](b);
});
$("#feed").addEventListener("keydown", e => {
  if (e.key !== "Enter" || !e.target.dataset.fix) return;
  e.preventDefault(); document.querySelector(`[data-fixgo="${e.target.dataset.fix}"]`).click();
});
$("#feed").addEventListener("change", e => {
  const c = e.target.closest("[data-sel]");
  if (!c) return;
  const id = c.dataset.id, k = +c.dataset.sel, set = pickedTracks.get(id) || new Set();
  if (c.checked) set.add(k); else set.delete(k);
  pickedTracks.set(id, set);
  const b = document.querySelector(`[data-artist="sel"][data-id="${id}"]`);
  if (b) { b.disabled = !set.size; b.textContent = T`Prendre la sélection (${set.size})`; }
});
