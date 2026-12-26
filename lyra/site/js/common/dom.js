/* Petits outils pour lire et écrire la page */
export const $ = selector => document.querySelector(selector);
export const each = (selector, f) => document.querySelectorAll(selector).forEach(f);

/* À appliquer à tout texte venu d'ailleurs avant de le mettre dans un gabarit HTML */
export function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
/* Les adresses deviennent des liens, sans la ponctuation qui les suit ; between reçoit le HTML d'entre elles */
export function linkify(s, between = html => html) {
  return s.split(/(https?:\/\/[^\s<]*[^\s<.,;:!?)»"'])/).map((x, i) => i % 2
    ? `<a href="${esc(x)}" target="_blank" rel="noopener">${esc(x.length > 42 ? x.slice(0, 40) + "…" : x)}</a>` : between(esc(x))).join("");
}

/* Un choix parmi plusieurs boutons : en valeur à l'écran, et dit par un lecteur d'écran */
export function press(button, on) {
  button.classList.toggle("on", on); button.setAttribute("aria-pressed", String(on));
}
/* Redessine une zone sans perdre la place de qui se déplace au clavier */
export function keepFocus(box, draw) {
  const id = x => x.tagName + x.id + JSON.stringify(x.dataset), was = document.activeElement;
  const key = box.contains(was) && id(was);
  draw();
  const now = key && [...box.querySelectorAll(was.tagName)].find(x => id(x) === key);
  if (now) now.focus({ preventScroll: true });
}
