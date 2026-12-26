/* Propositions pendant la frappe */
import { api } from "../common/api.js";
import { $, esc } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { icon } from "../common/icons.js";
import { onReset } from "../common/session.js";
import { refresh, setBusy, startPoll } from "./feed.js";

const input = $("#text");
let timer = null, asked = 0, found = null;      // asked : écarte la réponse d'une frappe dépassée

const close = () => { $("#sugg").classList.add("hidden"); found = null; };
export function hideSuggestions() { clearTimeout(timer); asked++; close(); }
onReset(() => { hideSuggestions(); $("#sugg").innerHTML = ""; });

export function suggestSoon() {
  clearTimeout(timer);
  const q = input.value.trim();
  if (q.length < 2 || /https?:\/\//i.test(q) || q.includes("\n")) { close(); return; }
  timer = setTimeout(() => suggest(q), 280);
}
export async function suggest(q) {
  const n = ++asked;
  try {
    const r = await api("/api/suggest?q=" + encodeURIComponent(q));
    if (n !== asked || input.value.trim() !== q) return;
    found = r; draw();
  } catch (e) { close(); }
}
/* Le texte cherché, en gras */
function hl(text, q) {
  const t = esc(text), i = text.toLowerCase().indexOf(q.toLowerCase());
  if (i < 0) return t;
  return esc(text.slice(0, i)) + "<mark>" + esc(text.slice(i, i + q.length)) + "</mark>" + esc(text.slice(i + q.length));
}
function draw() {
  const r = found, box = $("#sugg");
  if (!r || (!r.words.length && !r.items.length)) { close(); return; }
  const words = r.words.map((w, k) => `<button class="row word" data-sw="${k}"><span class="ic">${icon("search")}</span><span class="tx">${hl(w, r.q)}</span></button>`).join("");
  const items = r.items.map((it, k) => {
    const img = it.cover ? `<img class="ic${it.type === "artist" ? " round" : ""}" src="${esc(it.cover)}" alt="" loading="lazy" referrerpolicy="no-referrer">`
                         : `<span class="ic${it.type === "artist" ? " round" : ""}">${icon(it.type === "artist" ? "user" : "music")}</span>`;
    if (it.type === "artist") return `<button class="row" data-si="${k}">${img}<span class="tx"><b>${esc(it.name)}</b><span>${T`Artiste`}</span></span>
        <span data-full class="go${it.follow ? " done" : ""}" data-sfollow="${k}">${it.follow ? T`Suivi` : T`Suivre`}</span></button>`;
    const sub = [it.video ? T`Vidéo` : T`Titre`, it.artist, it.duration].filter(Boolean).map(esc).join(" · ");
    return `<button class="row" data-si="${k}">${img}<span class="tx"><b>${esc(it.title)}</b><span>${sub}</span></span>
        <span class="go plus" aria-label="${T`Ajouter à Lyrathek`}">${icon("plus")}</span></button>`;
  }).join("");
  box.innerHTML = words + items;
  box.classList.remove("hidden");
}
$("#sugg").addEventListener("mousedown", e => e.preventDefault());   // garder le clavier ouvert
$("#sugg").addEventListener("click", async e => {
  const r = found; if (!r) return;
  const w = e.target.closest("[data-sw]");
  if (w) { input.value = r.words[+w.dataset.sw]; input.focus(); suggest(input.value); return; }
  const fo = e.target.closest("[data-sfollow]"), row = e.target.closest("[data-si]");
  if (!row) return;
  const it = r.items[+row.dataset.si];
  if (fo) {
    if (it.follow) return;
    fo.textContent = "…";
    try { await api("/api/artists/follow", { body: { browseId: it.browseId, name: it.name, cover: it.cover, cap: 25 } });
          it.follow = "1"; fo.textContent = T`Suivi`; fo.classList.add("done"); setBusy(); refresh(true); startPoll(); }
    catch (err) { alert(err.message); fo.textContent = T`Suivre`; }
    return;
  }
  close(); input.value = ""; input.style.height = "";
  try { await api("/api/pick", { body: it }); setBusy(); }
  catch (err) { alert(err.message); }
  refresh(true); startPoll();
});
input.addEventListener("blur", () => setTimeout(() => { if (document.activeElement !== input) close(); }, 150));
input.addEventListener("focus", () => { if (found && input.value.trim() === found.q) draw(); });
