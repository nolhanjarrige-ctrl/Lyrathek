/* Copier, avec une solution de secours quand la page n'est pas en HTTPS */
import { T } from "./i18n.js";

async function copy(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch (e) {}
  const box = document.createElement("textarea");
  box.value = text; document.body.append(box); box.select();
  try { return document.execCommand("copy"); } catch (e) { return false; } finally { box.remove(); }
}
/* Le bouton dit « Copié » un instant */
export async function copyFrom(button, text) {
  if (!await copy(text)) return;
  const label = button.dataset.label ??= button.textContent;
  button.textContent = T`Copié`;
  setTimeout(() => button.textContent = label, 1500);
}
