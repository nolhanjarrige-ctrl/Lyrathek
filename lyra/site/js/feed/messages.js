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
    const cls = kind === "ok" ? "btn small" : "btn ghost small";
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

/* Ce que Lyrathek demande : trois versions à écouter, ou la fiche d'un artiste */
export function questionHtml(it) {
  if (it.artist) return artistHtml(it);
  const cards = it.buttons.filter(b => b.cand), plain = it.buttons.filter(b => !b.cand), sure = it.buttons.some(b => b.data.startsWith("ok:"));
  const name = cards.length ? cards[0].cand.title.replace(/ [([].*/, "") : "";
  const fix = it.hint ? T`Un indice ? DJ, paroles, « funk », « remix »…` : T`Pas le bon ? Écris « Artiste - Titre »`;
  const title = it.hint && cards.length ? T`Quelle est la bonne version ?` : !cards.length ? it.text.split("\n")[0].replace(markRe, "") : sure ? T`${name} : c'est bien ça ?` : T`${name} : c'est lequel ?`;
  return `<div class="ask"><div class="askHead"><div><b>${esc(typeset(title))}</b>${cards.length ? `<div class="hint">${T`Écoute un extrait, puis touche le bon morceau.`}</div>` : it.hint ? `<div class="hint">${esc(typeset(it.text.split("\n").at(-1)))}</div>` : ""}</div>
      <div class="row">${plain.map(b => candHtml(b, it)).join("")}</div></div>
    <div class="choices">${cards.map(b => candHtml(b, it)).join("")}</div>
    ${it.pid ? `<div class="fix"><input placeholder="${esc(fix)}" aria-label="${esc(fix)}" data-fix="${it.id}">
      <button class="btn small ghost" data-fixgo="${it.id}">OK</button></div>` : ""}</div>`;
}

/* Une réponse à garder sous les yeux : ni les étapes d'un travail, ni les arrivées, qui ont leur liste */
export const isAnswer = it => it.kind !== "artist" && !it.artist && !it.step && !it.choice && !it.buttons.length && !it.arrival || it.kind === "me";
export function answerHtml(it) {
  const found = it.text.match(markRe), lead = found && it.text.search(markRe) === 0 ? found[0] : "", sign = lead && markIcon(lead.trim());
  // Les émojis écrits par la personne restent ; seul le signe d'un envoi, mis devant par Lyrathek, devient une icône
  const text = it.kind === "me" ? T`Demandé : ${linkify(it.text.slice(lead.length))}` : linkify(typeset(it.text.slice(lead.length)), marks);
  return `<div class="msg ${it.kind}">${sign || icon(it.kind === "me" ? "up" : "music")}<div>${text}</div><span class="when">${hhmm(it.ts)}</span></div>`;
}
