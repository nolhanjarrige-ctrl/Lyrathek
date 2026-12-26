/* Le lecteur : la file et le son, sans rien d'affiché. Il prévient par des évènements
   sur « audio » : track (autre morceau ou autre file), star, problem (avec le message). */
import { api } from "../common/api.js";
import { T } from "../common/i18n.js";
import { onReset, onStart, session } from "../common/session.js";
import { preview, stopPreview } from "../feed/preview.js";

export const audio = new Audio(); audio.preload = "auto";
export const queue = { list: [], i: -1, base: null, repeat: "", at: 0, source: "" };   // base : l'ordre d'origine, si mélangé ; source : voir library/cards.js
let mp3 = false, fails = 0, counted = false;
export const current = () => queue.list[queue.i];
export const tell = (event, detail) => audio.dispatchEvent(new CustomEvent(event, { detail }));

/* La file reste dans le navigateur, avec le nom de sa personne */
export function saveQueue() {
  if (!session.user) return;
  const from = Math.max(0, queue.i - 50), list = queue.list.slice(from, from + 500);
  const place = new Map(list.map((s, k) => [s, k]));                 // base : les places de l'ordre d'origine
  try {
    localStorage.setItem("lyraQueue", JSON.stringify({ user: session.user, list, i: queue.i - from,
      base: queue.base && queue.base.filter(s => place.has(s)).map(s => place.get(s)), repeat: queue.repeat, source: queue.source, at: audio.currentTime || queue.at }));
  } catch (e) {}
}
onStart(() => {
  if (queue.list.length) return;
  try {
    const s = JSON.parse(localStorage.getItem("lyraQueue") || "null");
    if (s && s.user === session.user && s.list[s.i]) { Object.assign(queue, { list: s.list, i: s.i, base: s.base ? s.base.map(k => s.list[k]) : null, repeat: s.repeat, at: s.at || 0, source: s.source || "" }); tell("track"); }
  } catch (e) {}
});
onReset(() => {
  audio.pause(); audio.removeAttribute("src"); audio.load();
  Object.assign(queue, { list: [], i: -1, base: null, repeat: "", at: 0, source: "" });
  tell("track");
});

export function playList(list, i, mixed, source = "") {
  if (!list.length) return;
  queue.source = source;
  queue.base = null; queue.list = list.slice(); fails = 0;
  if (mixed) { queue.i = -1; shuffle(true); i = 0; }   // -1 : aucun morceau à garder en tête
  playAt(i);
}
export function shuffle(on) {
  const now = current();
  if (on) {
    queue.base = queue.list.slice();
    const rest = queue.list.filter((s, k) => k !== queue.i || !now);
    for (let k = rest.length - 1; k > 0; k--) { const j = Math.floor(Math.random() * (k + 1)); [rest[k], rest[j]] = [rest[j], rest[k]]; }
    queue.list = now ? [now, ...rest] : rest; if (now) queue.i = 0;
  } else if (queue.base) {
    queue.list = queue.base; queue.base = null; queue.i = Math.max(0, queue.list.indexOf(now));
  }
}
function load(at) {
  queue.at = at || 0; if (!at) counted = false;
  audio.src = `/api/music/stream?id=${encodeURIComponent(current().id)}${mp3 ? "&mp3=1" : ""}`;
}
export function playAt(i, at) {
  if (!queue.list[i]) return;
  queue.i = i; mp3 = false; load(at); start(); tell("track"); saveQueue();
  api("/api/music/heard", { body: { id: current().id } }).catch(() => {});
}
function start() {
  stopPreview();                                      // un extrait en cours
  if (!audio.getAttribute("src")) load(queue.at);
  audio.play().catch(() => {});
}
export function toggle() { if (current()) audio.paused ? start() : audio.pause(); }
export function next(auto) {
  if (auto && queue.repeat === "one") { playAt(queue.i); return; }
  if (queue.i + 1 < queue.list.length) playAt(queue.i + 1);
  else if (queue.repeat === "all") playAt(0);
  else if (auto) { load(0); tell("track"); }
}
export function prev() { if (audio.currentTime > 4 || queue.i < 1) { audio.currentTime = 0; queue.at = 0; } else playAt(queue.i - 1); }
export const duration = () => Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : (current() || {}).duration || 0;

/* Avancer, même avant que le morceau soit chargé */
export function seek(t) { if (audio.readyState > 0) audio.currentTime = t; else queue.at = t; }
/* Une copie : le même morceau peut être deux fois dans la file */
export function enqueue(s) { s = { ...s }; queue.list.push(s); if (queue.base) queue.base.push(s); saveQueue(); }

audio.addEventListener("loadedmetadata", () => { if (queue.at && Number.isFinite(audio.duration)) audio.currentTime = queue.at; queue.at = 0; });
audio.addEventListener("playing", () => { fails = 0; });
audio.addEventListener("pause", saveQueue);
audio.addEventListener("ended", () => next(true));
audio.addEventListener("error", async () => {
  const s = current();
  if (!audio.getAttribute("src") || !s) return;
  if (!mp3) { mp3 = true; load(audio.currentTime || queue.at); audio.play().catch(() => {}); return; }   // format inconnu du navigateur, ou réseau coupé
  audio.removeAttribute("src"); audio.load();
  let why = T`Ce morceau ne peut pas être lu.`;
  try { await api("/api/music/song?id=" + encodeURIComponent(s.id)); } catch (err) { why = err.message; }
  if (current() !== s || audio.getAttribute("src")) return;       // autre chose a été choisi entre-temps
  tell("problem", T`${s.title} : ${why}`);
  if (++fails < 3 && queue.i + 1 < queue.list.length) next(false);
});
audio.addEventListener("timeupdate", () => {
  const t = audio.currentTime, d = duration();
  if (counted || !d || t <= Math.min(d / 2, 240)) return;
  counted = true;                               // assez écouté pour compter dans les statistiques
  api("/api/music/heard", { body: { id: current().id, on: true } }).catch(() => {});
});
window.addEventListener("pagehide", saveQueue);
preview.addEventListener("play", () => audio.pause());

if (navigator.mediaSession) {
  const on = (a, f) => { try { navigator.mediaSession.setActionHandler(a, f); } catch (e) {} };
  on("play", start); on("pause", () => audio.pause()); on("nexttrack", () => next(false)); on("previoustrack", prev);
  on("seekto", d => { if (d.seekTime !== undefined) audio.currentTime = d.seekTime; });
}
