/* Les pochettes de la bibliothèque, avec une icône à la place de celles qui manquent */
import { esc } from "./dom.js";
import { icon } from "./icons.js";

export const coverUrl = (id, size) => `/api/music/cover?id=${encodeURIComponent(id)}&size=${size}`;
export const coverHtml = (id, size, fallback = "music") => id
  ? `<img class="art" src="${esc(coverUrl(id, size))}" alt="" loading="lazy" data-icon="${fallback}">` : `<span class="art">${icon(fallback)}</span>`;
document.addEventListener("error", e => {
  if (!e.target.dataset || !e.target.dataset.icon) return;
  const s = document.createElement("span"); s.className = "art"; s.innerHTML = icon(e.target.dataset.icon); e.target.replaceWith(s);
}, true);
