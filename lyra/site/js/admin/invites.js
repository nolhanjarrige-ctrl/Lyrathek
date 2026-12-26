/* Admin : créer, partager et retirer un code d'invitation */
import { api } from "../common/api.js";
import { copyFrom } from "../common/clipboard.js";
import { $, esc } from "../common/dom.js";
import { LOCALE, T } from "../common/i18n.js";

const fullLink = l => new URL(l, location.origin).href;
function share(link, code, button) {
  link = fullLink(link);
  const text = T`Rejoins Lyrathek : ta musique en streaming, sans pub. Inscris-toi ici (code ${code}) :`;
  if (navigator.share) navigator.share({ title: "Lyrathek", text, url: link }).catch(() => {});
  else copyFrom(button, text + " " + link);
}
function inviteHtml(i) {
  const exp = i.expires ? T`expire le ${new Date(i.expires + "T12:00").toLocaleDateString(LOCALE)}` : T`sans limite`;
  return `<div class="inv"><div class="c">${esc(i.code)}</div>
      <div class="hint">${i.note ? esc(i.note) + " · " : ""}${esc(exp)}</div>
    <div class="acts"><button class="btn" data-inv-share="${esc(i.link)}" data-code="${esc(i.code)}">${T`Partager`}</button>
    <button class="btn ghost" data-inv-copy="${esc(i.link)}">${T`Copier`}</button>
    <button class="btn ghost" data-inv-revoke="${esc(i.code)}">${T`Retirer`}</button></div></div>`;
}
/* fresh : le code qui vient d'être créé, montré en premier */
export async function loadInvites(fresh) {
  const box = $("#invites");
  if (!box) return;
  try {
    const r = await api("/api/admin/invites");
    box.innerHTML = `<b>${T`Invitations`}</b>
      <div class="hint mt4">${T`Crée un code et envoie le lien : la personne arrive sur la page d'inscription, code déjà rempli. Un code = un compte.`}</div>
      <div class="inv-form">
        <input id="invNote" placeholder="${T`Pour qui ? (facultatif)`}" maxlength="60">
        <select id="invDays" aria-label="${T`Validité`}"><option value="7">${T`valable 7 j`}</option><option value="30">${T`valable 30 j`}</option><option value="">${T`sans limite`}</option></select>
        <button class="btn" id="invNew">${T`Créer`}</button>
      </div>
      ${fresh ? `<div class="newinv"><b>${T`Nouveau code :`} <span class="c star">${esc(fresh.code)}</span></b>
        <div class="lk">${esc(fullLink(fresh.link))}</div>
        <button class="btn" data-inv-share="${esc(fresh.link)}" data-code="${esc(fresh.code)}">${T`Partager`}</button>
        <button class="btn ghost" data-inv-copy="${esc(fresh.link)}">${T`Copier le lien`}</button></div>` : ""}
      <div class="mt10">${r.active.length ? r.active.map(inviteHtml).join("") : `<div class="hint">${T`Aucun code actif.`}</div>`}</div>
      ${r.done.length ? `<details class="mt8"><summary class="hint">${T`Codes utilisés / expirés (${r.done.length})`}</summary>
        ${r.done.map(i => `<div class="hint mt4"><span class="c">${esc(i.code)}</span> — ${i.state === "utilisé" ? "→ " + esc(i.used_by) : T`expiré`}${i.note ? " · " + esc(i.note) : ""}</div>`).join("")}</details>` : ""}`;
  } catch (err) { box.innerHTML = `<b>${T`Invitations`}</b><div class="err">${esc(err.message)}</div>`; }
}
$("#admin").addEventListener("keydown", e => { if (e.key === "Enter" && e.target.id === "invNote") $("#invNew").click(); });
$("#admin").addEventListener("click", async e => {
  const t = e.target.closest("[data-inv-share],[data-inv-copy],[data-inv-revoke],#invNew");
  if (!t) return;
  if (t.id === "invNew") {
    t.disabled = true;
    try {
      const r = await api("/api/admin/invites", { body: { note: $("#invNote").value, days: $("#invDays").value } });
      await loadInvites(r);
    } catch (err) { alert(err.message); }
    t.disabled = false;
  } else if (t.dataset.invShare) share(t.dataset.invShare, t.dataset.code, t);
  else if (t.dataset.invCopy) copyFrom(t, fullLink(t.dataset.invCopy));
  else if (t.dataset.invRevoke) {
    if (!confirm(T`Retirer le code ${t.dataset.invRevoke} ? Il ne pourra plus servir.`)) return;
    try { await api("/api/admin/invites/revoke", { body: { code: t.dataset.invRevoke } }); await loadInvites(); }
    catch (err) { alert(err.message); }
  }
});
