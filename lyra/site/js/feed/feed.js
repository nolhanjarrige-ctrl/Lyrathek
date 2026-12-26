/* « Demander » : le fil des demandes, relu régulièrement, et les réponses aux propositions */
import { api } from "../common/api.js";
import { $, esc, keepFocus } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { onReset, onStart, session } from "../common/session.js";
import { onTab } from "../common/tabs.js";
import { albumsShown, expanded, pickedTracks } from "./artist.js";
import { emptyHtml, messageHtml } from "./messages.js";
import { loadSide } from "./side.js";
import { stopPreview, syncPreview, togglePreview } from "./preview.js";

let shown = "", last = "";                      // ce qui est affiché, et le dernier message
let timer = null, round = 0, busy = false, sending = "";
const warmed = new Set();                       // messages dont les extraits sont déjà préparés

/* Un travail vient d'être demandé : relire plus souvent */
export const setBusy = () => { busy = true; };
/* « Envoi de… », affiché à la place de l'état de la file jusqu'à setSending("") */
export function setSending(text) { sending = text; if (text) setStatus({}); }

let said = "";                                  // réécrit seulement s'il change : un lecteur d'écran le relirait
function say(html) { if (html !== said) $("#status").innerHTML = said = html; }
export const showWork = text => say(`<span class="dot"></span> ${esc(text)}`);

function setStatus(q) {
  if (sending) { showWork(sending); return; }
  busy = q.running || (q.waiting > 0 && !q.pause);
  say(q.running ? `<span class="dot"></span> ${T`Je m'en occupe…`}`
    : q.pause ? T`Pause jusqu'à ${q.pause}, la suite reprend toute seule.`
    : q.waiting ? `<span class="dot"></span> ${T`En attente (${q.waiting})…`}` : "");
}

function render(items) {
  const feed = $("#feed");
  keepFocus(feed, () => { feed.innerHTML = items.length ? items.map(messageHtml).join("") : emptyHtml(); });
  if (!items.length) return;
  const newest = items.at(-1).id;
  if (newest !== last) {                        // nouveau message seulement ; leur nombre, lui, est plafonné
    last = newest;
    window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });
  }
  for (const it of items) {                      // prépare les extraits
    if (it.buttons.some(b => b.cand) && !warmed.has(it.id)) {
      warmed.add(it.id);
      api("/api/warm", { body: { id: it.id } }).catch(() => {});
    }
  }
  syncPreview();
}

export async function refresh(force) {
  if (!session.user) return;
  try {
    const r = await api("/api/feed");
    setStatus(r.queue);
    const now = JSON.stringify(r.items);
    const typing = document.activeElement && document.activeElement.dataset && document.activeElement.dataset.fix;
    if ((now !== shown || force) && !typing) { shown = now; render(r.items); loadSide(); }
  } catch (e) {}
}
export function startPoll() {
  stopPoll();
  const mine = round;                           // arrêté ou relancé pendant une lecture : celui-ci s'arrête là
  const tick = async () => { await refresh(); if (mine === round) timer = setTimeout(tick, busy ? 2000 : 6000); };
  timer = setTimeout(tick, 1500);
}
function stopPoll() { clearTimeout(timer); round++; }
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && session.user) { refresh(); startPoll(); } else stopPoll();
});

onTab("feed", () => { last = ""; loadSide(true); refresh(true); });
onStart(() => { refresh(); startPoll(); });
onReset(() => {
  stopPreview(); stopPoll();
  shown = last = said = ""; busy = false; sending = "";
  for (const kept of [warmed, pickedTracks, expanded, albumsShown]) kept.clear();
  $("#feed").innerHTML = $("#status").innerHTML = "";
});

$("#feed").addEventListener("click", async e => {
  const p = e.target.closest("[data-play]");
  if (p) { togglePreview(p.dataset.id, p.dataset.play); return; }
  const v = e.target.closest("[data-view]");
  if (v) { albumsShown[v.dataset.view === "albums" ? "add" : "delete"](v.dataset.id); stopPreview(); refresh(true); return; }
  const al = e.target.closest("[data-album]");
  if (al) {
    al.disabled = true;
    try { await api("/api/artist", { body: { id: al.dataset.id, mode: "album", k: +al.dataset.album } }); setBusy(); }
    catch (err) { alert(err.message); }
    al.disabled = false; refresh(true); startPoll(); return;
  }
  const alt = e.target.closest("[data-artalt]");
  if (alt) {
    stopPreview(); alt.disabled = true;
    try { await api("/api/artist", { body: { id: alt.dataset.id, mode: "alt", k: +alt.dataset.artalt } }); setBusy(); }
    catch (err) { alert(err.message); alt.disabled = false; }
    refresh(true); startPoll(); return;
  }
  const fo = e.target.closest("[data-follow]");
  if (fo) {
    const cap = +(document.querySelector(`[data-capfor="${fo.dataset.follow}"]`) || {}).value || 0;
    fo.disabled = true;
    try { await api("/api/artists/follow", { body: { id: fo.dataset.follow, cap } }); setBusy(); }
    catch (err) { alert(err.message); fo.disabled = false; }
    refresh(true); startPoll(); return;
  }
  const m = e.target.closest("[data-more]");
  if (m) { expanded.add(m.dataset.more); refresh(true); return; }
  const ar = e.target.closest("[data-artist]");
  if (ar) {
    const id = ar.dataset.id, mode = ar.dataset.artist, chosen = [...(pickedTracks.get(id) || [])];
    if (mode === "all" && !confirm(T`Télécharger tous les morceaux de cet artiste qui ne sont pas encore dans Lyrathek ?`)) return;
    stopPreview(); ar.disabled = true;
    try { await api("/api/artist", { body: { id, mode, picks: chosen } }); pickedTracks.delete(id); setBusy(); }
    catch (err) { alert(err.message); ar.disabled = false; }
    refresh(true); startPoll(); return;
  }
  const b = e.target.closest("[data-act]");
  if (b) {
    stopPreview();
    b.disabled = true;
    try { await api("/api/action", { body: { id: b.dataset.id, data: b.dataset.act } }); setBusy(); }
    catch (err) { alert(err.message); }
    refresh(true); startPoll(); return;
  }
  const g = e.target.closest("[data-fixgo]");
  if (g) {
    const inp = document.querySelector(`[data-fix="${g.dataset.fixgo}"]`);
    if (!inp.value.trim()) { inp.focus(); return; }
    g.disabled = true;
    try { await api("/api/correct", { body: { id: g.dataset.fixgo, text: inp.value.trim() } }); inp.blur(); setBusy(); }
    catch (err) { alert(err.message); g.disabled = false; }
    refresh(true); startPoll();
  }
});
$("#feed").addEventListener("keydown", e => {
  if (e.key !== "Enter" || !e.target.dataset.fix) return;
  e.preventDefault(); document.querySelector(`[data-fixgo="${e.target.dataset.fix}"]`).click();
});
$("#feed").addEventListener("change", e => {
  const c = e.target.closest("[data-sel]");
  if (!c) return;
  const id = c.dataset.id, k = +c.dataset.sel;
  const set = pickedTracks.get(id) || new Set();
  c.checked ? set.add(k) : set.delete(k);
  pickedTracks.set(id, set);
  const b = document.querySelector(`[data-artist="sel"][data-id="${id}"]`);
  if (b) { b.disabled = !set.size; b.textContent = T`Prendre la sélection (${set.size})`; }
});
