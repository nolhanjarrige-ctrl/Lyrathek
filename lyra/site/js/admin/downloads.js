/* Admin : téléchargements */
import { api } from "../common/api.js";
import { $ } from "../common/dom.js";
import { T } from "../common/i18n.js";

export function downloadsHtml(d) {
  return `<div class="card" id="dlBox"><b>${T`Téléchargements`}</b>
    <div class="st ${d.on ? "ok" : "wait"} mt4">${d.on ? T`Activés` : T`Coupés`}</div>
    ${d.on ? `<div class="hint mt4">${T`${d.hour} morceau(x) dans la dernière heure, ${d.total} au plus. Morceaux seuls : ${d.user} par heure et par compte.`}</div>`
      : `<div class="dlwarn">${T`Lyrathek peut chercher sur Internet les morceaux demandés et les télécharger, pour un usage personnel. Le droit d'auteur et les conditions des sites s'appliquent, et ils changent selon les pays.`}<br>${T`Tu es responsable de ce que ton serveur télécharge et des personnes que tu invites.`}</div>`}
    <div class="acts">
      ${d.locked ? "" : `<button class="btn small${d.on ? " ghost" : ""}" data-dl="${d.on ? 0 : 1}">${d.on ? T`Couper les téléchargements` : T`J'ai lu et j'active les téléchargements`}</button>`}
      <button class="btn ghost small" data-dltest>${T`Tester`}</button></div>
    ${d.locked ? `<div class="hint mt6">${T`Ce réglage est imposé par la variable ${"LYRA_DOWNLOADS"} du serveur.`}</div>` : ""}
    <div class="hint mt6" id="dlRes" role="status"></div></div>`;
}
$("#admin").addEventListener("click", async e => {
  const sw = e.target.closest("[data-dl]"), test = e.target.closest("[data-dltest]");
  if (sw) {
    sw.disabled = true;
    try { $("#dlBox").outerHTML = downloadsHtml(await api("/api/admin/downloads", { body: { on: sw.dataset.dl === "1" } })); }
    catch (err) { alert(err.message); sw.disabled = false; }
  } else if (test) {
    test.disabled = true; $("#dlRes").textContent = T`Essai en cours…`;
    try {
      const r = await api("/api/admin/downloads/test", { body: {} });
      $("#dlRes").textContent = r.ok ? T`Les téléchargements marchent depuis ce serveur.`
        : T`Les téléchargements sont refusés : ${r.why}. C'est fréquent sur un serveur loué. Le reste de Lyrathek fonctionne.`;
    } catch (err) { $("#dlRes").textContent = err.message; }
    test.disabled = false;
  }
});
