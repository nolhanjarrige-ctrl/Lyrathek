/* La zone de texte de « Demander » */
import { api } from "../common/api.js";
import { $ } from "../common/dom.js";
import { onReset } from "../common/session.js";
import { openTab } from "../common/tabs.js";
import { refresh, setBusy, startPoll } from "./feed.js";
import { hideSuggestions, suggest, suggestSoon } from "./suggestions.js";

const input = $("#text");
input.addEventListener("input", () => { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 140) + "px";
  input.style.overflowY = input.scrollHeight > 140 ? "auto" : "hidden"; suggestSoon(); });
input.addEventListener("keydown", e => {
  const rows = [...document.querySelectorAll("#sugg .row")];
  if (!$("#sugg").classList.contains("hidden") && rows.length && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
    e.preventDefault();
    let i = rows.findIndex(r => r.classList.contains("on"));
    rows.forEach(r => r.classList.remove("on"));
    i = e.key === "ArrowDown" ? (i + 1) % rows.length : (i <= 0 ? rows.length - 1 : i - 1);
    rows[i].classList.add("on"); rows[i].scrollIntoView({ block: "nearest" }); return;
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
  $("#sendBtn").disabled = true;
  hideSuggestions();
  try { await api("/api/send", { body: { text: t } }); input.value = ""; input.style.height = ""; setBusy(); }
  catch (err) { alert(err.message); }
  finally { $("#sendBtn").disabled = false; refresh(true); startPoll(); }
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
