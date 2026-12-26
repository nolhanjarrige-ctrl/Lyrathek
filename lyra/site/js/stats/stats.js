/* « Stats » : ce qui est demandé, et les clics */
import { api } from "../common/api.js";
import { loadWorld } from "../common/countries.js";
import { $, esc, keepFocus } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { onReset } from "../common/session.js";
import { onTab } from "../common/tabs.js";
import { openView } from "../library/library.js";
import { playList } from "../player/player.js";
import { filtersHtml, mapHtml, statsHtml } from "./cards.js";

/* Les choix en cours ; data : la dernière réponse, world : la carte */
const START = { period: "month", who: "me", country: "", data: null };
const chosen = { ...START, world: null };
let asked = 0;

async function loadStats() {
  const n = ++asked;
  if (!chosen.data) $("#stats").innerHTML = `<div class="hint">${T`Chargement…`}</div>`;
  try {
    const [data, world] = await Promise.all([api(`/api/stats?period=${chosen.period}&who=${encodeURIComponent(chosen.who)}`),
      loadWorld().catch(() => ({ paths: {}, dots: {} }))]);
    if (n !== asked) return;
    chosen.data = data; chosen.world = world;
    keepFocus($("#statsPane"), () => {
      [$("#stPeriod").innerHTML, $("#stWho").innerHTML] = filtersHtml(chosen);
      $("#stats").innerHTML = statsHtml(chosen);
    });
  } catch (err) { if (n === asked) $("#stats").innerHTML = `<div class="err">${esc(err.message)}</div>`; }
}
onTab("stats", loadStats);
onReset(() => {
  asked++; Object.assign(chosen, START);
  $("#stats").innerHTML = $("#stPeriod").innerHTML = $("#stWho").innerHTML = "";
});

const songsOf = async ids => (await Promise.allSettled(ids.map(id => api("/api/music/song?id=" + encodeURIComponent(id))))).flatMap(x => x.status === "fulfilled" ? x.value.songs : []);
$("#statsPane").addEventListener("click", async e => {
  const b = e.target.closest("[data-period],[data-who],[data-cc],[data-play1],[data-find],#stPlay"); if (!b) return;
  const d = b.dataset;
  if (d.period) { chosen.period = d.period; chosen.country = ""; loadStats(); }
  else if (d.who) { chosen.who = d.who; chosen.country = ""; loadStats(); }
  else if (d.cc) { chosen.country = chosen.country === d.cc ? "" : d.cc; keepFocus($("#stats"), () => { $("#stMap").outerHTML = mapHtml(chosen); }); }
  else if (d.find) openView({ k: "search", q: d.find });
  else {
    b.disabled = true;
    try {
      const list = await songsOf(d.play1 ? [d.play1] : chosen.data.tracks.map(t => t.id));
      if (list.length) playList(list, 0); else alert(T`Ce morceau n'est plus dans la bibliothèque.`);
    } finally { b.disabled = false; }
  }
});
/* La valeur touchée, survolée ou atteinte avec les flèches s'écrit au-dessus du graphique */
const readTip = e => showTip(e.target.closest("[data-tip]"));
function showTip(x) {
  const was = $("#stats .at");
  if (was && was !== x) { const out = was.closest(".card").querySelector(".read"); out.textContent = out.dataset.rest; was.classList.remove("at"); }
  if (!x || x === was) return;
  const out = x.closest(".card").querySelector(".read");
  if (!out.dataset.rest) out.dataset.rest = out.textContent;
  out.textContent = x.dataset.tip; x.classList.add("at");
}
$("#statsPane").addEventListener("pointermove", readTip);      // pas « over » : défiler sous une souris immobile n'est pas montrer
$("#statsPane").addEventListener("click", readTip);
$("#statsPane").addEventListener("keydown", e => {
  const chart = e.target.closest(".bars,.heat"), row = chart && chart.matches(".heat") ? 24 : 1;
  const way = chart && { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -row, ArrowDown: row }[e.key];
  if (!way) return;
  e.preventDefault();
  const all = [...chart.querySelectorAll("[data-tip]")], at = all.findIndex(x => x.classList.contains("at"));
  showTip(at < 0 ? all[way > 0 ? 0 : all.length - 1] : all[at + way] || all[at]);
});
$("#statsPane").addEventListener("change", async e => {
  if (e.target.id !== "stPublic") return;
  try { await api("/api/stats/public", { body: { on: e.target.checked } }); } catch (err) { alert(err.message); }
  loadStats();
});
