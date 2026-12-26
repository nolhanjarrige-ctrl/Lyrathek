/* Admin : playlists de fêtes */
import { api } from "../common/api.js";
import { $, esc } from "../common/dom.js";
import { LOCALE, T } from "../common/i18n.js";
import { plainName } from "../common/icons.js";

export function fetesHtml(fx) {
  if (!fx) return "";
  const d = s => new Date(s + "T12:00").toLocaleDateString(LOCALE, { day: "numeric", month: "short" });
  return `<div class="card"><b>${T`Playlists de fêtes`}</b>
    <div class="hint">${T`Communes à tous, créées ${fx.before} j avant, retirées ${fx.after} j après. Portées par le compte ${esc(fx.owner || T`— (aucun admin connecté)`)}.`}</div>
    <div class="fetes mt8">${fx.items.map(x => `<div class="fete"><div class="t">${esc(plainName(x.name))}
        <div class="hint">${d(x.start)} → ${d(x.end)}${x.live ? T` · en ligne (${x.count} morceaux)` : ""}${x.forced ? T` · essai` : ""}</div></div>
        ${x.forced ? `<button class="btn ghost small" data-fete="${esc(x.key)}" data-stop="1">${T`Retirer`}</button>`
          : x.active ? "" : `<button class="btn ghost small" data-fete="${esc(x.key)}">${T`Créer maintenant`}</button>`}</div>`).join("")}</div></div>`;
}
$("#admin").addEventListener("click", async e => {
  const b = e.target.closest("[data-fete]"); if (!b) return;
  b.disabled = true;
  try { await api("/api/admin/fete", { body: { key: b.dataset.fete, stop: !!b.dataset.stop } });
        b.textContent = b.dataset.stop ? T`Retirée` : T`Dans la file…`; }
  catch (err) { alert(err.message); b.disabled = false; }
});
