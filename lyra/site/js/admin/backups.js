/* Admin : sauvegardes */
import { api } from "../common/api.js";
import { $, esc } from "../common/dom.js";
import { dateTime } from "../common/format.js";
import { LOCALE, T } from "../common/i18n.js";

const size = n => Math.ceil(n / (n < 1e6 ? 1e3 : 1e6)).toLocaleString(LOCALE, { style: "unit", unit: n < 1e6 ? "kilobyte" : "megabyte" });
export function backupsHtml(list) {
  return `<div class="card" id="bkBox"><b>${T`Sauvegardes de Lyrathek`}</b>
    <div class="hint mt4">${T`Demandes, playlists suivies, invitations et réglages des comptes. La musique et les mots de passe n'y sont pas. Une par nuit, les 10 dernières sont gardées.`}</div>
    ${list.length ? `<select class="mt8 wide" id="bkList" aria-label="${T`Sauvegarde`}">${list.map(b => `<option value="${esc(b.name)}">${esc(dateTime(b.ts))} · ${size(b.size)}</option>`).join("")}</select>` : `<div class="hint mt6">${T`Aucune sauvegarde pour l'instant.`}</div>`}
    <div class="acts">
      <button class="btn small" data-bk="new">${T`Sauvegarder maintenant`}</button>
      ${list.length ? `<button class="btn ghost small" data-bk="get">${T`Télécharger`}</button><button class="btn ghost small" data-bk="back">${T`Restaurer`}</button>` : ""}
      <button class="btn ghost small" data-bk="file">${T`Restaurer un fichier`}</button></div>
    <input type="file" id="bkFile" accept=".zip,application/zip" class="hidden">
    <div class="hint mt6" id="bkRes" role="status"></div></div>`;
}
async function restoreBackup(query, opts) {
  if (!confirm(T`Remplacer les données actuelles de Lyrathek par cette sauvegarde ? Les données actuelles sont d'abord sauvegardées. La musique ne change pas.`)) return;
  $("#bkRes").textContent = T`Restauration en cours, Lyrathek redémarre…`;
  try { await api("/api/admin/restore" + query, opts); }
  catch (err) { $("#bkRes").textContent = err.message; return; }
  for (let i = 0; i < 40; i++) {
    await new Promise(ok => setTimeout(ok, 1500));
    try { await fetch("/api/me"); location.reload(); return; } catch (e) {}
  }
}
$("#admin").addEventListener("click", async e => {
  const b = e.target.closest("[data-bk]");
  if (!b) return;
  const name = $("#bkList") ? encodeURIComponent($("#bkList").value) : "";
  if (b.dataset.bk === "file") $("#bkFile").click();
  else if (b.dataset.bk === "get") location.href = "/api/admin/backup?name=" + name;
  else if (b.dataset.bk === "back") restoreBackup("?name=" + name, { body: {} });
  else {
    b.disabled = true;
    try {
      $("#bkBox").outerHTML = backupsHtml((await api("/api/admin/backup", { body: {} })).backups);
      $("#bkRes").textContent = T`Sauvegarde faite.`;
    } catch (err) { $("#bkRes").textContent = err.message; b.disabled = false; }
  }
});
$("#admin").addEventListener("change", e => {
  if (e.target.id !== "bkFile" || !e.target.files[0]) return;
  const f = e.target.files[0]; e.target.value = "";
  restoreBackup("", { body: f, raw: true });
});
