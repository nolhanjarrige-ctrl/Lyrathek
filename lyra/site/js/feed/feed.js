/* « Demandes » : les questions en attente, ce qui est en cours et les dernières réponses.
   Le fil est relu régulièrement, même depuis une autre page, pour le nombre en haut à droite. */
import { api } from "../common/api.js";
import { $, each, esc, keepFocus } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { onReset, onStart, session } from "../common/session.js";
import { isTab, onTab } from "../common/tabs.js";
import { refreshLibrary } from "../library/side.js";
import { loadArrivals } from "./arrivals.js";
import { albumsShown, expanded, pickedTracks } from "./artist.js";
import { answerHtml, isAnswer, questionHtml } from "./messages.js";
import { stopPreview, syncPreview } from "./preview.js";

const ANSWERS = 10;                             // réponses montrées
let arrived = null;                             // la dernière arrivée annoncée
let shown = "", timer = null, round = 0, busy = false, sending = "";
const warmed = new Set();                       // messages dont les extraits sont déjà préparés

/* Un travail vient d'être demandé : relire plus souvent */
export const setBusy = () => { busy = true; };
/* « Envoi de… », affiché à la place de l'état de la file jusqu'à setSending("") */
export function setSending(text) { sending = text; if (text) drawWork({}, []); }

let said = "";                                  // réécrit seulement s'il change : un lecteur d'écran le relirait
function say(html) {
  if (html !== said) $("#status").innerHTML = said = html;
  $("#nowBox").classList.toggle("hidden", !html);
}
const work = (title, sub, share) => `<div class="work"><b><span class="dot"></span>${esc(title)}</b>${sub ? `<div class="hint">${esc(sub)}</div>` : ""}
  ${share === undefined ? "" : `<div class="progress"><i style="width:${Math.round(share * 100)}%"></i></div>`}</div>`;
export const showWork = text => say(work(text));

/* q : la file, telle que la donne le serveur (busy_info) */
function drawWork(q, items) {
  if (sending) { showWork(sending); return; }
  busy = q.running || (q.waiting > 0 && !q.pause);
  document.body.classList.toggle("working", !!busy);
  const p = q.progress, step = [...items].reverse().find(it => it.kind !== "me"), rest = [q.pause && T`reprise à ${q.pause}`, q.waiting && T`${q.waiting} autre(s) en attente`].filter(Boolean).join(" · ");
  if (p) say(work(p.label, [T`${p.done} sur ${p.total} morceaux`, rest].filter(Boolean).join(" · "), p.done / p.total));
  else if (q.running) say(work(step && step.step ? step.text.split("\n")[0].replace(/^\p{Extended_Pictographic}\uFE0F?\s*/u, "") : T`Je m'en occupe…`, rest));
  else if (q.pause || q.waiting) say(work(q.pause ? T`Pause` : T`En attente`, rest));
  else say("");
}

const isQuestion = it => it.buttons.length > 0 || (it.artist && !it.used);
function render(items) {
  const questions = items.filter(isQuestion).reverse().sort((a, b) => !!a.artist - !!b.artist), answers = items.filter(isAnswer).slice(-ANSWERS).reverse();
  each(".count", x => { x.textContent = questions.length; x.classList.toggle("hidden", !questions.length); });
  $(".req").setAttribute("aria-label", questions.length ? T`Demandes, ${questions.length} à choisir` : T`Demandes`);
  $("#askN").textContent = questions.length > 1 ? T`${questions.length} questions` : "";
  keepFocus($("#feed"), () => { $("#feed").innerHTML = questions.map(questionHtml).join("") || `<div class="hint">${T`Rien à choisir pour l'instant.`}</div>`; });
  $("#log").innerHTML = answers.map(answerHtml).join(""); $("#logBox").classList.toggle("hidden", !answers.length);
  if (isTab("feed")) for (const it of questions) {      // prépare les extraits
    if (it.buttons.some(b => b.cand) && !warmed.has(it.id)) {
      warmed.add(it.id);
      api("/api/warm", { body: { id: it.id } }).catch(() => {});
    }
  }
  syncPreview();
  const newest = (items.filter(it => it.arrival).at(-1) || {}).id || "";
  if (arrived !== null && newest && newest !== arrived) refreshLibrary();
  arrived = newest;
}

export async function refresh(force) {
  if (!session.user) return;
  const id = session.id;
  try {
    const r = await api("/api/feed");
    if (id !== session.id) return;
    drawWork(r.queue, r.items);
    const now = JSON.stringify(r.items);
    const typing = document.activeElement && document.activeElement.dataset && document.activeElement.dataset.fix;
    if ((now !== shown || force) && !typing) { shown = now; render(r.items); if (isTab("feed")) loadArrivals(); }
  } catch (e) {}
}
export function startPoll() {
  stopPoll();
  const mine = round;                           // arrêté ou relancé pendant une lecture : celui-ci s'arrête là
  const tick = async () => { await refresh(); if (mine === round) timer = setTimeout(tick, busy ? 2000 : 6000); };
  timer = setTimeout(tick, 1500);
}
function stopPoll() { clearTimeout(timer); round++; }
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && session.user) { refresh(); startPoll(); } else stopPoll();
});

onTab("feed", () => refresh(true));
onStart(() => { refresh(); startPoll(); });
onReset(() => {
  stopPreview(); stopPoll();
  shown = ""; busy = false; sending = ""; say(""); render([]); document.body.classList.remove("working"); arrived = null;
  for (const kept of [warmed, pickedTracks, expanded, albumsShown]) kept.clear();
});
