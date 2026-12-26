/* Admin : les comptes, ce que chacun a demandé, et les supprimer */
import { api } from "../common/api.js";
import { $, esc } from "../common/dom.js";
import { ago, hhmm } from "../common/format.js";
import { T } from "../common/i18n.js";
import { icon, marks } from "../common/icons.js";

export function accountsHtml(users) {
  const rows = users.map(u => `<details class="urow"><summary><div>
          <div class="u">${esc(u.user)}</div><div class="hint">${u.last ? T`vu ${ago(u.last)}` : T`jamais venu sur le site`}</div>
          <div class="pills">
            <span class="pill">${T`${u.asked} demande(s) 7 j`}</span>
            <span class="pill">${T`${u.added} ajout(s) 7 j`}</span>
            ${u.fails ? `<span class="pill bad">${T`${u.fails} échec(s)`}</span>` : ""}
            ${u.waiting ? `<span class="pill warn">${T`${u.waiting} choix en attente`}</span>` : ""}
            ${u.lost ? `<span class="pill bad">${T`${u.lost} jamais arrivé(s)`}</span>` : ""}
            <span class="pill${u.playlist ? "" : " warn"}">${u.playlist ? T`playlist reliée` : T`playlist à reconnecter`}</span>
            ${u.shortcut ? `<span class="pill">${T`raccourci`}</span>` : ""}
          </div></div>${icon("right")}</summary>
          <div class="flog">${u.feed.map(i => `<div class="${i.kind === "me" ? "me" : ""}"><span class="hint">${hhmm(i.ts)}</span> ${marks(esc(i.text))}</div>`).join("")}</div>
          ${u.can_delete ? `<div class="acts"><button class="btn ghost small" data-deluser="${esc(u.user)}">${T`Supprimer ce compte`}</button></div>` : ""}
        </details>`).join("");
  return `<div class="card users">${rows || `<div class="hint">${T`Aucune demande pour l'instant.`}</div>`}</div>`;
}
$("#admin").addEventListener("click", async e => {
  const b = e.target.closest("[data-deluser]");
  if (!b) return;
  const user = b.dataset.deluser;
  if (!confirm(T`Supprimer le compte « ${user} » ? Il ne pourra plus se connecter, ni ici ni dans l'application. Ses playlists, ses favoris et ses demandes sont effacés pour toujours. Les morceaux qu'il a ajoutés restent.`)) return;
  b.disabled = true;
  try { await api("/api/admin/users/delete", { body: { user } }); $("#admin").dispatchEvent(new Event("reload")); }
  catch (err) { alert(err.message); b.disabled = false; }
});
