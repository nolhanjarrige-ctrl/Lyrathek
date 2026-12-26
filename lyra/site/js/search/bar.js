/* La barre du haut : cherche dans la musique déjà là, et demande celle qui manque.
   Un lien part tout de suite ; un nom ouvre la page des résultats. */
import { api } from "../common/api.js";
import { $ } from "../common/dom.js";
import { onReset } from "../common/session.js";
import { onMove, openTab, wide } from "../common/tabs.js";
import { refresh, setBusy, startPoll } from "../feed/feed.js";
import { openView } from "../library/library.js";
import { hideSuggestions, point, rows, suggest, suggestSoon } from "./suggestions.js";

const input = $("#text"), isLink = text => /https?:\/\//i.test(text);
const drawClear = () => $("#clearBtn").classList.toggle("hidden", !input.value);
const fill = text => { input.value = text; drawClear(); };

input.addEventListener("input", () => { drawClear(); suggestSoon(); });
input.addEventListener("keydown", e => {
  const list = rows();
  if (list.length && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
    e.preventDefault();
    const i = list.findIndex(r => r.classList.contains("on"));
    point(e.key === "ArrowDown" ? (i + 1) % list.length : (i <= 0 ? list.length - 1 : i - 1));
  } else if (e.key === "Escape") hideSuggestions();
  else if (e.key === "Enter" && !e.isComposing) {
    e.preventDefault();
    const on = list.find(r => r.classList.contains("on"));
    if (on) on.click(); else search();
  }
});
$("#clearBtn").addEventListener("click", () => { fill(""); hideSuggestions(); input.focus(); });
$("#libAdd").addEventListener("click", () => focusSearch());
document.addEventListener("click", e => { if (e.target.closest("[data-ask-focus]")) focusSearch(); });

export function focusSearch() {
  if (!wide.matches) openTab("search");
  input.focus();
}
let searched = "";                               // la recherche affichée : elle quitte la barre avec sa page
onMove(page => { if (page !== "search" && input.value && input.value === searched) fill(""); });
function search() {
  const q = input.value.trim();
  if (!q) return;
  if (isLink(q)) { sendText(q); return; }
  hideSuggestions(); input.blur(); input.value = searched = q;
  openView({ k: "search", q });
}

/* Envoie une demande : la réponse arrive dans la page « Demandes » */
let sending = false;
export async function sendText(text) {
  if (sending) return;                           // Entrée deux fois de suite
  sending = true; hideSuggestions();
  try {
    await api("/api/send", { body: { text } }); setBusy();
    if (input.value.trim() === text) fill("");   // sinon, la suite est déjà en train d'être écrite
    openTab("feed");
  } catch (err) { alert(err.message); }
  finally { sending = false; refresh(true); startPoll(); }
}
/* Un texte venu d'un autre site : la personne le voit et l'envoie elle-même */
export function offerText(text) { fill(text.slice(0, 500)); focusSearch(); }
/* Remplit la barre : un lien part tout de suite, un nom attend un choix */
export function fillText(text) {
  fill(text.slice(0, 500));
  if (isLink(text)) sendText(input.value.trim()); else { focusSearch(); suggest(input.value.trim()); }
}
onReset(() => { fill(""); sending = false; });
