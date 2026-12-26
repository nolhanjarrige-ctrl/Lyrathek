/* Écouter l'extrait d'une proposition avant de la choisir */
import { each } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { PAUSE, PLAY } from "../common/icons.js";

export const preview = new Audio();
preview.preload = "auto";
let playing = null, state = "";                // clé « message|proposition », et "" | "load" | "on"

export function togglePreview(id, data) {
  const key = id + "|" + data;
  if (playing === key && state) { stopPreview(); return; }
  playing = key; state = "load"; syncPreview();
  preview.src = `/api/preview?id=${encodeURIComponent(id)}&d=${encodeURIComponent(data)}`;
  preview.play().catch(() => {});
}
export function stopPreview() {
  if (!playing) return;
  preview.pause(); preview.removeAttribute("src"); preview.load();
  playing = null; state = ""; syncPreview();
}
/* Remet les boutons du fil en accord avec ce qui joue */
export function syncPreview() {
  each(".cand", c => {
    const mine = c.dataset.key === playing;
    const btn = c.querySelector(".play");
    c.classList.toggle("playing", mine && state === "on");
    btn.classList.toggle("load", mine && state === "load");
    btn.classList.toggle("on", mine && state === "on");
    btn.innerHTML = mine && state === "on" ? PAUSE : PLAY;
    if (!mine) c.querySelector(".prog").style.width = "0";
  });
}
preview.addEventListener("playing", () => { if (playing) { state = "on"; syncPreview(); } });
preview.addEventListener("waiting", () => { if (playing) { state = "load"; syncPreview(); } });
preview.addEventListener("ended", stopPreview);
preview.addEventListener("error", () => {
  if (!playing || !preview.getAttribute("src")) return;
  stopPreview(); alert(T`Extrait indisponible pour cette version, désolé.`);
});
preview.addEventListener("timeupdate", () => {
  const c = playing && [...document.querySelectorAll(".cand")].find(x => x.dataset.key === playing);
  if (c && preview.duration) c.querySelector(".prog").style.width = (preview.currentTime / preview.duration * 100) + "%";
});
