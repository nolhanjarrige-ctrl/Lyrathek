/* Ce qu'on voit du lecteur : la barre du bas et le panneau complet, qui montrent la même chose */
import { coverHtml, coverUrl } from "../common/covers.js";
import { $, each } from "../common/dom.js";
import { mmss } from "../common/format.js";
import { T } from "../common/i18n.js";
import { icon, PAUSE, PLAY } from "../common/icons.js";
import { onReset } from "../common/session.js";
import { drawStar, markSongs, setStar, songClick, songHtml } from "../library/songs.js";
import { audio, current, duration, next, prev, queue, saveQueue, seek, shuffle, toggle } from "./player.js";

let quiet = null;                               // efface l'erreur une fois lue
function showProblem(text) {
  clearTimeout(quiet);
  $("#nowErr").textContent = $("#barErr").textContent = text; document.body.classList.toggle("problem", !!text);
}
let dragging = false;                           // la barre est tenue du doigt : ne pas la bouger
const fill = x => x.style.setProperty("--v", (x.value - x.min) / (x.max - x.min) * 100 + "%");   // la partie déjà lue de la barre
function showTime(t, d) {
  each(".seek", x => { x.value = d ? t / d * 1000 : 0; fill(x); x.setAttribute("aria-valuetext", mmss(t)); });
  each("[data-t=now]", x => x.textContent = mmss(t));
}
function drawTimes() {
  each("[data-t=end]", x => x.textContent = mmss(duration()));
  const off = !!audio.getAttribute("src") && audio.readyState > 0 && !Number.isFinite(audio.duration);
  each(".seek", x => x.disabled = off);
}
function drawPlay() {
  const on = !audio.paused, wait = on && audio.readyState < 3;
  each("[data-pp]", b => { b.innerHTML = on ? PAUSE : PLAY; b.classList.toggle("load", wait);
    b.setAttribute("aria-label", on ? T`Pause` : T`Lecture`); });
  if (navigator.mediaSession) navigator.mediaSession.playbackState = !current() ? "none" : on ? "playing" : "paused";
  markSongs();
}
function drawNow() {
  const s = current();
  document.body.classList.toggle("music", !!s);
  drawModes(); each("[data-pp],[data-next],[data-prev],[data-nowstar],#now .seek", x => { x.disabled = !s; });
  if (!s) { $("#nowArt").innerHTML = coverHtml(); $("#now [data-now=title]").textContent = T`Rien en lecture`; drawPlay(); return; }
  $("#nowArt").innerHTML = coverHtml(s.cover, 96); $("#sheetArt").innerHTML = coverHtml(s.cover, 600);
  each("[data-now=title]", x => x.textContent = s.title);
  each("[data-now=artist]", x => x.textContent = s.artist);
  drawStars(s); drawTimes(); drawPlay();
  showTime(queue.at, s.duration);
  $("#nowProg").style.width = (s.duration ? queue.at / s.duration * 100 : 0) + "%";
  if ($("#sheet").open) drawQueue();
  if (navigator.mediaSession && window.MediaMetadata) {
    navigator.mediaSession.metadata = new MediaMetadata({ title: s.title, artist: s.artist, album: s.album,
      artwork: s.cover ? [{ src: location.origin + coverUrl(s.cover, 300), sizes: "300x300" }] : [] });
  }
}
function drawModes() {
  each("[data-shuf]", b => b.setAttribute("aria-pressed", String(!!queue.base)));
  each("[data-rep]", b => {
    b.setAttribute("aria-pressed", String(!!queue.repeat)); b.innerHTML = icon(queue.repeat === "one" ? "one" : "repeat");
    b.setAttribute("aria-label", queue.repeat === "one" ? T`Répéter ce morceau` : queue.repeat ? T`Répéter la liste` : T`Ne pas répéter`);
  });
}
const drawStars = s => each("[data-nowstar]", b => drawStar(b, s));
function drawQueue() {
  const from = Math.max(0, queue.i - 3);
  $("#queue").innerHTML = queue.list.slice(from, from + 100).map((s, k) => songHtml(s, "q", from + k)).join("");
  markSongs();
}
function togglePanel(open) {
  const d = $("#sheet");
  if (open && !d.open) { d.showModal(); drawQueue(); }
  if (!open && d.open) d.close();
}

audio.addEventListener("track", drawNow);
audio.addEventListener("star", () => drawStars(current()));
audio.addEventListener("problem", e => showProblem(e.detail));
audio.addEventListener("playing", () => { clearTimeout(quiet); quiet = setTimeout(showProblem, 6000, ""); });   // le temps de lire
for (const e of ["playing", "play", "pause", "waiting", "emptied"]) audio.addEventListener(e, drawPlay);
audio.addEventListener("durationchange", drawTimes);
audio.addEventListener("timeupdate", () => {
  const t = audio.currentTime, d = duration();
  if (!dragging) showTime(t, d);
  $("#nowProg").style.width = (d ? Math.min(100, t / d * 100) : 0) + "%";
});
onReset(() => {
  togglePanel(false); showProblem(""); dragging = false;
  $("#nowArt").innerHTML = $("#sheetArt").innerHTML = $("#queue").innerHTML = "";
  each("[data-now]", x => x.textContent = "");
  drawNow();
  if (navigator.mediaSession) navigator.mediaSession.metadata = null;
});

/* Les boutons */
$("#now").addEventListener("click", e => {
  if (!e.target.isConnected || !current()) return;                            // une icône remplacée par ce même clic
  if (e.target.closest("[data-queue],.spick") || !e.target.closest("button,input,.nmid,.nvol")) togglePanel(true);
});
$("#sheet").addEventListener("click", e => { if (e.target === $("#sheet")) togglePanel(false); });
$("#sheetClose").addEventListener("click", () => togglePanel(false));
each("[data-pp]", b => b.addEventListener("click", toggle));
each("[data-next]", b => b.addEventListener("click", () => next(false)));
each("[data-prev]", b => b.addEventListener("click", prev));
each("[data-shuf]", b => b.addEventListener("click", () => { if (current()) { shuffle(!queue.base); drawNow(); saveQueue(); } }));
each("[data-rep]", b => b.addEventListener("click", () => { queue.repeat = { "": "all", all: "one", one: "" }[queue.repeat]; drawNow(); saveQueue(); }));
each("[data-nowstar]", b => b.addEventListener("click", () => setStar(current(), !current().star)));
$("#queue").addEventListener("click", songClick);
each(".seek", x => {
  x.addEventListener("input", () => { dragging = true; fill(x); each("[data-t=now]", y => y.textContent = mmss(x.value / 1000 * duration())); });
  x.addEventListener("change", () => { dragging = false; seek(x.value / 1000 * duration()); });
  // Relâchée là où elle a été prise, la barre n'envoie pas « change »
  for (const name of ["pointerup", "pointercancel", "blur"]) x.addEventListener(name, () => setTimeout(() => { dragging = false; }));
  x.addEventListener("keydown", e => {                          // au clavier, 5 secondes à la fois
    const way = { ArrowLeft: -5, ArrowDown: -5, ArrowRight: 5, ArrowUp: 5 }[e.key];
    if (!way) return;
    e.preventDefault();
    const t = Math.min(duration(), Math.max(0, (audio.readyState > 0 ? audio.currentTime : queue.at) + way));
    seek(t); showTime(t, duration());
  });
});
function volume(v) { audio.volume = v / 100; each(".vol-in", x => { x.value = v; fill(x); }); }
each(".vol-in", x => x.addEventListener("input", () => { volume(x.value); try { localStorage.setItem("lyraVol", x.value); } catch (e) {} }));
let vol0 = 100; try { vol0 = localStorage.getItem("lyraVol") ?? 100; } catch (e) {}
volume(vol0);
drawNow();
document.addEventListener("keydown", e => {
  if (e.key !== " " || !current() || e.target.closest("input,textarea,select,button,a,summary")) return;
  e.preventDefault(); toggle();
});
