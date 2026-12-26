/* « Arrivés aujourd'hui », dans « Demandes » */
import { api } from "../common/api.js";
import { coverHtml } from "../common/covers.js";
import { $, esc } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { PLAY } from "../common/icons.js";
import { onReset, session } from "../common/session.js";
import { playOne } from "../library/songs.js";

const MOST = 8;
export async function loadArrivals() {
  const id = session.id;
  let items;
  try { items = (await api("/api/recent")).items; } catch (e) { return; }
  if (id !== session.id) return;
  const day = new Date().toDateString(), today = items.filter(e => new Date(e.ts * 1000).toDateString() === day);
  $("#arrTitle").textContent = today.length ? T`Arrivés aujourd'hui` : T`Derniers arrivés`;
  $("#arrivals").innerHTML = (today.length ? today : items).slice(0, MOST).map(e => `<div class="line"><button class="spick" ${e.sid ? `data-one="${esc(e.sid)}"` : "disabled"}>
    ${coverHtml(e.sid, 96)}<span class="tx"><b>${esc(e.title)}</b><span>${esc(e.artist)}${e.status === "wait" ? " · " + T`en cours` : today.length ? "" : " · " + esc(e.ago)}</span></span>${e.sid ? `<span class="pb">${PLAY}</span>` : ""}</button></div>`).join("")
    || `<div class="hint">${T`Rien pour l'instant.`}</div>`;
}
$("#arrivals").addEventListener("click", e => { const one = e.target.closest("[data-one]"); if (one) playOne(one.dataset.one); });
onReset(() => { $("#arrivals").innerHTML = ""; });
