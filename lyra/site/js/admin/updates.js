/* Admin : mises à jour de Lyrathek */
import { api } from "../common/api.js";
import { $, esc } from "../common/dom.js";
import { dateTime } from "../common/format.js";
import { T } from "../common/i18n.js";
import { onReset, session } from "../common/session.js";

let state = null;                               // la dernière réponse du serveur
export const startUpdates = u => updatesHtml(state = u);
onReset(() => { state = null; });

/* found : une version prête à installer */
function updatesHtml(u, found) {
  const l = u.last, when = l && dateTime(l.ts);
  const fresh = l && Date.now() / 1000 - l.ts < 3600;
  const said = !l ? "" : l.result === "ok" ? T`Version ${esc(l.version)} installée le ${when}.`
    : l.result === "same" ? T`Déjà à jour, vérifié le ${when}.`
    : l.result === "running" ? (fresh ? T`Installation de la version ${esc(l.version)}…` : "")
    : l.result === "unreachable" ? T`Le ${when}, la nouvelle version n'a pas pu être téléchargée.`
    : l.result === "refused" ? T`La version ${esc(l.version)} n'a pas démarré le ${when} : l'ancienne est revenue, rien n'est perdu. Lyrathek attendra la suivante.`
    : l.result === "local" ? T`Cette image a été construite sur ton serveur : Lyrathek ne la remplace pas.`
    : T`La mise à jour du ${when} n'a pas abouti. Rien n'a changé.`;
  return `<div class="card" id="upBox"><b>${T`Mises à jour`}</b>
    <div class="hint mt4">${T`Lyrathek ${esc(u.version)}`} · <a href="${esc(u.notes)}" target="_blank" rel="noopener">${T`Nouveautés`}</a></div>
    ${u.can ? `<div class="st ${u.on ? "ok" : "wait"} mt4">${u.on ? T`Automatiques` : T`À la main`}</div>
      <div class="hint mt4">${u.on ? T`Chaque nuit, Lyrathek installe la nouvelle version publiée sur GitHub s'il y en a une. Tes données sont sauvegardées avant, et l'ancienne version revient si la nouvelle ne démarre pas.`
        : T`Lyrathek peut installer tout seul, la nuit, les nouvelles versions publiées sur GitHub.`}</div>`
      : `<div class="hint mt4">${T`Lyrathek ne peut pas se mettre à jour tout seul ici.`} ${T`La marche à suivre est dans la documentation.`}</div>`}
    ${said ? `<div class="hint mt6">${said}</div>` : ""}
    <div class="acts">
      ${u.can && !u.locked ? `<button class="btn small${u.on ? " ghost" : ""}" data-up="${u.on ? "off" : "on"}">${u.on ? T`Couper les mises à jour automatiques` : T`Activer les mises à jour automatiques`}</button>` : ""}
      ${found && u.can ? `<button class="btn small" data-up="now">${T`Installer la version ${esc(found)}`}</button>` : `<button class="btn ghost small" data-up="check">${T`Chercher maintenant`}</button>`}</div>
    ${u.can && u.locked ? `<div class="hint mt6">${T`Ce réglage est imposé par la variable ${"LYRA_AUTO_UPDATE"} du serveur.`}</div>` : ""}
    <div class="hint mt6" id="upRes" role="status"></div></div>`;
}
$("#admin").addEventListener("click", async e => {
  const b = e.target.closest("[data-up]"); if (!b) return;
  const what = b.dataset.up, draw = found => { $("#upBox").outerHTML = updatesHtml(state, found); };
  b.disabled = true;
  try {
    if (what === "check") {
      $("#upRes").textContent = T`Recherche en cours…`;
      const r = await api("/api/admin/updates/check", { body: {} });
      draw(r.ready ? r.latest : "");
      $("#upRes").textContent = r.ready ? T`La version ${r.latest} est disponible.`
        : r.newer ? T`La version ${r.latest} vient d'être publiée, ses fichiers ne sont pas encore prêts. Réessaie dans quelques minutes.` : T`Tu as la dernière version.`;
    } else if (what === "now") {
      if (!confirm(T`Installer la nouvelle version ? Lyrathek s'arrête une minute ou deux, puis cette page se recharge.`)) { b.disabled = false; return; }
      state = await api("/api/admin/updates/now", { body: {} });
      $("#upRes").textContent = T`Installation en cours, garde cette page ouverte…`;
      const was = JSON.stringify(state.last), from = state.version, visit = session.id;
      for (let i = 0; i < 200; i++) {                          // 10 minutes au plus
        await new Promise(ok => setTimeout(ok, 3000));
        if (session.id !== visit) return;                      // parti entre-temps
        let r; try { r = (await api("/api/admin")).updates; } catch (err) { continue; }
        if (r.version !== from) { location.reload(); return; }
        if (!r.asked && r.last && r.last.result !== "running" && JSON.stringify(r.last) !== was) { state = r; draw(); return; }
      }
      state = (await api("/api/admin")).updates; draw();
    } else { state = await api("/api/admin/updates", { body: { on: what === "on" } }); draw(); }
  } catch (err) { $("#upRes").textContent = err.message; b.disabled = false; }
});
