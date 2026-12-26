/* Admin : reconnaître le style d'un son, pour chercher les remix */
import { api } from "../common/api.js";
import { $, esc } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { onReset, session } from "../common/session.js";

let timer = null;
onReset(() => clearTimeout(timer));

const inside = s => `<b>${T`Style des sons inconnus`}</b>
  <div class="st ${s.on ? "ok" : "wait"} mt4">${s.on ? T`Activé` : T`Coupé`}</div>
  <div class="hint mt4">${T`Quand Shazam ne trouve pas, Lyrathek écoute s'il s'agit de funk, de phonk, de techno… et cherche d'abord ce genre de remix. Tout se passe sur ton serveur.`}</div>
  ${s.on || s.step ? "" : `<div class="hint mt6">${T`Télécharge environ 100 Mo, et demande 400 Mo de mémoire libre pendant quelques secondes par son.`}</div>`}
  ${s.step ? `<div class="hint mt6" role="status">${s.step === "model" ? T`Téléchargement du modèle : ${s.done} %` : s.step === "check" ? T`Essai sur ce serveur…` : T`Installation du moteur…`}</div>
    <div class="progress"><i style="width:${s.step === "model" ? 20 + Math.round(s.done * .7) : s.step === "check" ? 95 : 10}%"></i></div>`
    : `<div class="acts"><button class="btn small${s.on ? " ghost" : ""}" data-style="${s.on ? 0 : 1}">${s.on ? T`Couper et effacer le modèle` : T`Télécharger et activer`}</button></div>`}
  <div class="err" id="styleErr" role="alert">${s.error ? T`L'installation a échoué : ${esc(s.error)}` : ""}</div>`;

/* Pendant l'installation, on redemande où elle en est */
function follow(s) {
  clearTimeout(timer);
  if (!s.step) return;
  const visit = session.id;
  timer = setTimeout(async () => {
    if (!$("#styleBox")?.offsetParent) return;
    let now = s;
    try { now = await api("/api/admin/style"); } catch { /* on réessaie */ }
    if (session.id === visit && $("#styleBox")) draw(now);
  }, 1500);
}
function draw(s) { $("#styleBox").innerHTML = inside(s); follow(s); }
export function styleHtml(s) { follow(s); return `<div class="card" id="styleBox">${inside(s)}</div>`; }

$("#admin").addEventListener("click", async e => {
  const b = e.target.closest("[data-style]"); if (!b) return;
  b.disabled = true;
  try { draw(await api("/api/admin/style", { body: { on: b.dataset.style === "1" } })); }
  catch (err) { $("#styleErr").textContent = err.message; b.disabled = false; }
});
