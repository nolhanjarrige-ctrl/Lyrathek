/* Admin : réparer les tags. Analyser, montrer chaque changement, puis écrire ce qui est coché */
import { api } from "../common/api.js";
import { $, esc } from "../common/dom.js";
import { dateTime } from "../common/format.js";
import { T } from "../common/i18n.js";
import { onReset, session } from "../common/session.js";

/* all : tout est coché sauf `flipped` ; sinon rien n'est coché sauf `flipped` */
let state = null, rows = [], all = true, flipped = new Set(), timer = null;
function clear() { clearTimeout(timer); state = null; rows = []; all = true; flipped = new Set(); }
onReset(clear);

const LABELS = { title: T`Titre`, artist: T`Artiste`, album: T`Album`, albumartist: T`Artiste de l'album`, artists: T`Artistes`,
  date: T`Date`, genre: T`Genre`, tracknumber: T`Piste`, discnumber: T`Disque`, isrc: "ISRC" };
const picked = id => all !== flipped.has(id);
const count = () => all ? state.todo - flipped.size : flipped.size;

function rowHtml(it) {
  const changed = [], added = [];
  for (const [k, v] of Object.entries(it.new)) {
    const value = esc(v.join(", ")), old = it.old[k] || [];
    if (old.length) changed.push(`<div>${LABELS[k]}${T` :`} <s>${esc(old.join(", "))}</s> → <b>${value}</b></div>`);
    else added.push(`${LABELS[k]} ${value}`);
  }
  if (it.cover) added.push(T`Pochette, si elle est trouvée`);
  return `<label class="fixrow"><input type="checkbox" data-tagpick="${esc(it.id)}"${picked(it.id) ? " checked" : ""}>
    <span><b>${esc(it.title)}</b><span class="hint">${it.artist ? " · " + esc(it.artist) : ""}</span>${changed.join("")}
    ${added.length ? `<span class="hint">${T`Ajouté :`} ${added.join(" · ")}</span>` : ""}</span></label>`;
}
function saidHtml(s) {
  if (!s.last) return "";
  const failed = s.failed.length ? `<details class="mt6"><summary class="hint">${T`Pas faits : ${s.failed.length}`}</summary>${s.failed.map(f => `<div class="hint mt4">${esc(f.title)}${T` :`} ${esc(f.why)}</div>`).join("")}</details>` : "";
  const what = s.last === "scan" ? T`Analyse du ${dateTime(s.ts)}, ${s.done} morceau(x) lus.` : s.last === "apply" ? T`${s.repaired} morceau(x) réparés.` : T`Changements annulés.`;
  return `<div class="hint mt6">${what}${s.stopped ? " " + T`Arrêté avant la fin.` : ""}</div>${failed}`;
}
function busyHtml(s) {
  const label = s.state === "scan" ? T`Analyse en cours, rien n'est modifié.` : s.state === "apply" ? T`Écriture des tags…` : T`Annulation…`;
  return `<div class="hint mt6">${label} ${s.total ? T`${s.done} sur ${s.total} morceaux` : ""}</div>
    <div class="progress"><i style="width:${s.total ? Math.round(100 * s.done / s.total) : 0}%"></i></div>
    <div class="acts"><button class="btn ghost small" data-tags="stop">${T`Arrêter`}</button></div>`;
}
function readyHtml(s) {
  return `${saidHtml(s)}
    ${s.todo ? `<div class="row fixhead"><b>${T`${s.todo} morceau(x) à améliorer`}</b><button class="link" data-tags="${all && !flipped.size ? "none" : "all"}">${all && !flipped.size ? T`Tout décocher` : T`Tout cocher`}</button></div>
      <div class="fixes">${rows.map(rowHtml).join("")}
      ${rows.length < s.todo ? `<button class="btn ghost small" data-tags="more">${T`Afficher la suite (${s.todo - rows.length})`}</button>` : ""}</div>`
      : s.last ? `<div class="st ok mt6">${T`Rien à améliorer.`}</div>` : ""}
    <div class="acts">
      ${s.todo ? `<button class="btn small" data-tags="apply"${count() ? "" : " disabled"}>${T`Réparer les morceaux cochés (${count()})`}</button>` : ""}
      <button class="btn small${s.todo ? " ghost" : ""}" data-tags="scan">${s.last ? T`Refaire l'analyse` : T`Analyser la bibliothèque`}</button>
      ${s.repaired ? `<button class="btn ghost small" data-tags="undo">${T`Annuler les ${s.repaired} réparations`}</button>` : ""}</div>`;
}
function draw() {
  const box = $("#tagsBox"); if (!box) return;
  const top = box.querySelector(".fixes")?.scrollTop || 0;
  box.innerHTML = `<b>${T`Réparer les tags`}</b>
    <div class="hint mt4">${T`Lyrathek lit tes morceaux, nettoie les titres et cherche ce qui manque : date, genre, piste, pochette. Rien n'est écrit sans ton accord. Les fichiers gardent leur nom et leur place, et tu peux annuler.`}</div>
    ${["scan", "apply", "undo"].includes(state.state) ? busyHtml(state) : readyHtml(state)}
    <div class="err" id="tagsErr" role="alert"></div>`;
  if (top) box.querySelector(".fixes")?.scrollTo(0, top);
}
/* Une réponse du serveur ; tant qu'un travail tourne, on redemande */
function take(s) {
  state = s; rows = s.items; all = true; flipped = new Set(); draw();
  clearTimeout(timer);
  if (["scan", "apply", "undo"].includes(s.state)) timer = setTimeout(loadTags, 2000);
}
export async function loadTags() {
  if (!$("#tagsBox") || !$("#tagsBox").offsetParent) return;      // page quittée : elle recharge à son retour
  const visit = session.id;
  try { const s = await api("/api/admin/tags"); if (session.id === visit) take(s); }
  catch (err) { if (state) timer = setTimeout(loadTags, 5000); else $("#tagsBox").innerHTML = `<div class="err">${esc(err.message)}</div>`; }
}
$("#admin").addEventListener("change", e => {
  const id = e.target.dataset.tagpick; if (!id) return;
  if (flipped.has(id)) flipped.delete(id); else flipped.add(id);
  draw(); document.querySelector(`[data-tagpick="${id}"]`).focus();
});
$("#admin").addEventListener("click", async e => {
  const b = e.target.closest("[data-tags]"); if (!b) return;
  const what = b.dataset.tags;
  if (what === "all" || what === "none") { all = what === "all"; flipped = new Set(); draw(); return; }
  if (what === "apply" && !confirm(T`Écrire les tags de ${count()} morceau(x) ? Tu pourras annuler ensuite.`)) return;
  if (what === "undo" && !confirm(T`Remettre les anciens tags des morceaux réparés ?`)) return;
  b.disabled = true;
  try {
    if (what === "more") { rows.push(...(await api("/api/admin/tags?offset=" + rows.length)).items); draw(); }
    else take(await api("/api/admin/tags", { body: { do: what, ...(what === "apply" ? { all, ids: [...flipped] } : {}) } }));
  } catch (err) { $("#tagsErr").textContent = err.message; b.disabled = false; }
});
