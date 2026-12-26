/* Petits outils pour lire et écrire la page */
export const $ = selector => document.querySelector(selector);
export const each = (selector, f) => document.querySelectorAll(selector).forEach(f);

/* À appliquer à tout texte venu d'ailleurs avant de le mettre dans un gabarit HTML */
export function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
export function linkify(s) {
  return esc(s).replace(/https?:\/\/[^\s<]+/g, u => `<a href="${u}" target="_blank" rel="noopener">${u.length > 42 ? u.slice(0, 40) + "…" : u}</a>`);
}
