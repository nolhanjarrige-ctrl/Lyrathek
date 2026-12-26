/* La zone de texte de « Demander » */
import { api } from "../common/api.js";
import { $ } from "../common/dom.js";
import { onReset } from "../common/session.js";
import { openTab } from "../common/tabs.js";
import { refresh, setBusy, startPoll } from "./feed.js";
import { hideSuggestions, point, suggest, suggestSoon } from "./suggestions.js";

const input = $("#text");
function fit() {
  input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 140) + "px";
  input.style.overflowY = input.scrollHeight > 140 ? "auto" : "hidden";
}
input.addEventListener("input", () => { fit(); suggestSoon(); });
input.addEventListener("keydown", e => {
  const rows = [...document.querySelectorAll("#sugg .row")];
  if (!$("#sugg").classList.contains("hidden") && rows.length && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
    e.preventDefault();
    const i = rows.findIndex(r => r.classList.contains("on"));
    point(e.key === "ArrowDown" ? (i + 1) % rows.length : (i <= 0 ? rows.length - 1 : i - 1)); return;
  }
  if (e.key === "Escape") { hideSuggestions(); return; }
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    const on = document.querySelector("#sugg:not(.hidden) .row.on");
    if (on) { on.click(); return; }
    sendText();
  }
});
$("#sendBtn").addEventListener("click", sendText);

export async function sendText() {
  const t = input.value.trim();
  if (!t) { input.focus(); return; }
  if ($("#sendBtn").disabled) return;                // Entrée deux fois de suite
  $("#sendBtn").disabled = true;
  hideSuggestions();
  try { await api("/api/send", { body: { text: t } }); setBusy();
    if (input.value.trim() === t) { input.value = ""; input.style.height = ""; } }   // sinon, la suite est déjà en train d'être écrite
  catch (err) { alert(err.message); }
  finally { $("#sendBtn").disabled = false; refresh(true); startPoll(); }
}
/* Un texte venu d'un autre site : la personne le voit et l'envoie elle-même */
export function offerText(text) {
  input.value = text.slice(0, 500); fit(); $("#sendBtn").focus();
}
/* Remplit la zone : un lien part tout de suite, un nom attend un choix */
export function fillText(text, send) {
  input.value = text.slice(0, 500);
  if (send) sendText(); else { input.focus(); suggest(input.value); }
}
/* Depuis un autre onglet : « Demander ce morceau » */
export function askFor(text) {
  input.value = text; openTab("feed"); input.focus(); suggestSoon();
}
onReset(() => { input.value = ""; input.style.height = ""; $("#sendBtn").disabled = false; });
