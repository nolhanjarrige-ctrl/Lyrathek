/* « Mes ajouts » : les derniers morceaux, à écouter ou à retirer */
import { api } from "../common/api.js";
import { $, esc } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { PLAY } from "../common/icons.js";
import { onReset } from "../common/session.js";
import { onTab } from "../common/tabs.js";
import { setBusy, startPoll } from "../feed/feed.js";
import { playOne } from "../library/songs.js";
import { loadPlaylists } from "./playlists.js";

const STATUS = { ok: T`disponible`, wait: T`en cours`, lost: T`pas encore vu` };
onTab("recent", loadRecent);
onReset(() => { $("#recent").innerHTML = ""; });

async function loadRecent() {
  if (!document.body.classList.contains("simple")) loadPlaylists();
  const box = $("#recent");
  box.innerHTML = `<div class="hint">${T`Chargement…`}</div>`;
  try {
    const r = await api("/api/recent");
    if (!r.items.length) { box.innerHTML = `<div class="hint">${T`Rien pour l'instant.`}</div>`; return; }
    box.innerHTML = r.items.map(e => `<div class="item"><div><div class="t">${esc(e.title)}</div>
      <div class="a">${esc(e.artist)} · ${esc(e.ago)}${e.mine ? "" : " · " + esc(e.name)}</div>
      <div class="st ${e.status}">${STATUS[e.status] || ""}</div></div>
      ${e.sid ? `<button class="play" data-one="${esc(e.sid)}" aria-label="${T`Écouter`}">${PLAY}</button>` : ""}
      <button class="btn ghost small" data-undo="${esc(e.id)}" data-label="${esc(e.artist + " — " + e.title)}">${T`Retirer`}</button></div>`).join("");
  } catch (err) { box.innerHTML = `<div class="err">${esc(err.message)}</div>`; }
}
$("#recent").addEventListener("click", async e => {
  const one = e.target.closest("[data-one]");
  if (one) { playOne(one.dataset.one); return; }
  const b = e.target.closest("[data-undo]");
  if (!b) return;
  if (!confirm(T`Retirer « ${b.dataset.label} » de la bibliothèque ?`)) return;
  b.disabled = true;
  try {
    await api("/api/undo", { body: { id: b.dataset.undo } });
    b.closest(".item").style.opacity = .4; b.textContent = T`Retiré`;
    setBusy(); startPoll();
  } catch (err) { alert(err.message); b.disabled = false; }
});
