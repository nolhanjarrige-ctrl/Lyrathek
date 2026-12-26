/* Colonne de droite de « Demander » (grand écran) : les derniers ajouts */
import { api } from "../common/api.js";
import { $, esc } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { onReset } from "../common/session.js";

let read = 0;                                   // heure de la dernière lecture
export async function loadSide(now) {
  if (window.innerWidth < 1000 || !now && Date.now() - read < 15000) return;
  read = Date.now();
  try {
    const r = await api("/api/recent");
    $("#sideRecent").innerHTML = r.items.length ? r.items.slice(0, window.innerWidth < 1900 ? 7 : 12).map(e =>
      `<div class="side-it">${esc(e.title)}<div class="a">${esc(e.artist)} · ${esc(e.ago)}</div></div>`).join("")
      : T`Rien pour l'instant : demande ta première musique !`;
  } catch (e) {}
}
onReset(() => { read = 0; $("#sideRecent").textContent = "…"; });
