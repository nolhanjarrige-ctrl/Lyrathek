/* Le HTML d'un message du fil */
import { esc, linkify } from "../common/dom.js";
import { hhmm } from "../common/format.js";
import { T, typeset } from "../common/i18n.js";
import { icon, markIcon, markRe, marks, PLAY } from "../common/icons.js";
import { artistHtml } from "./artist.js";

/* Une proposition : pochette et extrait à écouter, ou un simple bouton */
function candHtml(b, item) {
  const c = b.cand;
  const kind = b.data.split(":")[0];
  if (!c) {
    const cls = kind === "no" ? "btn ghost small" : "btn small";
    return `<button class="${cls}" data-act="${esc(b.data)}" data-id="${item.id}">${esc(b.text.replace(markRe, ""))}</button>`;
  }
  const img = c.cover ? `<img src="${esc(c.cover)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : `<span class="noimg">${icon("music")}</span>`;
  const tag = kind === "ok" ? icon("check") : "";
  const key = item.id + "|" + b.data;
  return `<div class="cand" data-key="${esc(key)}">
    <button class="play" data-play="${esc(b.data)}" data-id="${item.id}" aria-label="${T`Écouter un extrait`}">${PLAY}</button>
    <button class="pick" data-act="${esc(b.data)}" data-id="${item.id}">${img}
    <span><span class="t">${esc(c.title)}</span><br><span class="a">${esc(c.artist)}${c.album && c.album !== c.title ? " · " + esc(c.album) : ""}</span></span>
    <span class="tag">${tag}</span></button><span class="prog"></span></div>`;
}

export const emptyHtml = () => `<div class="empty"><h2>${T`Qu'est-ce que tu veux écouter ?`}</h2>
      <p>${icon("pencil")}<span>${T`Écris le titre et l'artiste, par exemple « Angèle Balance ton quoi ».`}</span></p>
      <p>${icon("link")}<span>${T`Colle un lien YouTube, TikTok, Instagram, Spotify…`}</span></p>
      <p>${icon("mic")}<span>${T`Fais écouter une musique qui passe.`}</span></p>
      <div class="hint">${T`Le morceau arrive dans l'application quelques minutes après.`}</div></div>`;

export function messageHtml(it) {
  if (it.artist && !it.used) return artistHtml(it);
  let extra = "";
  if (it.buttons.length) {
    const cards = it.buttons.filter(b => b.cand);
    const plain = it.buttons.filter(b => !b.cand);
    extra += `<div class="choices">${cards.map(b => candHtml(b, it)).join("")}</div>`;
    if (plain.length) extra += `<div class="row">${plain.map(b => candHtml(b, it)).join("")}</div>`;
    if (it.pid) extra += `<div class="fix"><input placeholder="${T`Pas le bon ? Écris « Artiste - Titre »`}" data-fix="${it.id}">
      <button class="btn small" data-fixgo="${it.id}">OK</button></div>`;
  } else if (it.used) {
    extra += `<div class="used">${T`Choisi : ${marks(esc(it.used))}`}</div>`;
  }
  // Choix à faire : les pochettes remplacent la liste texte du bot, on ne
  // garde que sa 1re ligne (« Pas sûr… C'est lequel ? »).
  let text = it.text;
  if (it.kind === "bot" && it.choice) {
    text = text.split("\n")[0].trim();
    if (it.buttons.length && it.buttons.some(b => b.data.startsWith("ok:"))) text += T`\nC'est bien ça ? Sinon touche la bonne version.`;
    if (it.buttons.some(b => b.cand)) text += T`\nÉcoute un extrait, puis touche le bon morceau.`;
  }
  const lead = text.match(markRe) && text.search(markRe) === 0 ? text.match(markRe)[0] : "", sign = lead && markIcon(lead.trim());
  // Les émojis écrits par la personne restent ; seul le signe d'un envoi, mis devant par Lyrathek, devient une icône
  if (it.kind === "me") return `<div class="msg me">${sign ? sign + " " + linkify(text.slice(lead.length)) : linkify(text)}${extra}<span class="when">${hhmm(it.ts)}</span></div>`;
  return `<div class="msg bot">${sign || icon("music")}<div>${linkify(typeset(text.slice(lead.length)), marks)}</div>${extra ? `<div>${extra}</div>` : ""}<span class="when">${hhmm(it.ts)}</span></div>`;
}
