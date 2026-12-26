/* Les pages : onTab("nom", f) dit quoi charger à l'ouverture, openTab("nom", vue) ouvre.
   Chaque ouverture entre dans l'historique, le bouton Retour revient à la page d'avant,
   là où on l'avait laissée. Une « vue » précise la page : { k: "album", id } pour « play ». */
import { $, each } from "./dom.js";
import { T } from "./i18n.js";
import { onReset, onStart, session } from "./session.js";

const PAGES = {                                  // titre, et l'élément à montrer
  home: ["", "#homePane"], play: ["", "#playPane"], search: [T`Rechercher`, "#searchPane"], lib: [T`Bibliothèque`],
  feed: [T`Demandes`, "#feedPane"], recent: [T`Mes ajouts`, "#recentPane"], stats: [T`Statistiques`, "#statsPane"],
  admin: [T`Admin`, "#adminPane"], help: [T`Aide et application`, "#helpPane"],
};
/* Grand écran : la bibliothèque est toujours à gauche, et la page défile dans son cadre */
export const wide = matchMedia("(min-width:1000px)");
export const scroller = () => wide.matches ? $("#main") : document.scrollingElement;

const loaders = {}, moves = [];
let page = "home", turn = 0;
export const onTab = (name, f) => { loaders[name] = f; };
export const onMove = f => moves.push(f);          // f reçoit le nom de la page montrée, « search » pour une recherche
export const isTab = name => page === name;
export function setTitle(text) { $("#pageTitle").textContent = $("#barTitle").textContent = text; }

function select(name, view) {
  page = name;
  const lit = name !== "play" ? name : view && view.k === "search" ? "search" : "lib";
  document.body.dataset.page = name; document.body.dataset.lit = lit;
  each("[data-tab]", t => {
    const on = t.dataset.tab === lit;
    t.classList.toggle("on", on);
    if (on) t.setAttribute("aria-current", "page"); else t.removeAttribute("aria-current");
  });
  setTitle(PAGES[name][0]); $("#libBack").classList.add("hidden");
  for (const [other, [, pane]] of Object.entries(PAGES)) if (pane) $(pane).classList.toggle("hidden", other !== name);
  moves.forEach(f => f(lit));
}
/* y : la hauteur où revenir */
async function show(name, view, y = 0) {
  if (name === "lib" && wide.matches) name = "home";
  const mine = ++turn, back = y > 0;
  select(name, view); scroller().scrollTop = 0;
  if (loaders[name]) await loaders[name](view, back);
  if (back && mine === turn) scroller().scrollTop = y;
}
export function openTab(name, view = null, replace = false) {
  const now = history.state, state = { user: session.user, tab: name, view };
  if (!replace && now && now.tab === name && JSON.stringify(now.view) === JSON.stringify(view)) replace = true;
  if (!replace && now) history.replaceState({ ...now, y: scroller().scrollTop }, "");
  history[replace ? "replaceState" : "pushState"](state, "");
  return show(name, view);
}
/* L'historique peut venir d'une autre personne */
function resume(state) {
  if (state && state.user === session.user && PAGES[state.tab]) show(state.tab, state.view, state.y);
  else openTab("home", null, true);
}
window.addEventListener("popstate", e => { if (session.user) resume(e.state); });
wide.addEventListener("change", () => { if (session.user && page === "lib") openTab("home", null, true); });
document.addEventListener("click", e => {
  const b = e.target.closest("[data-tab],[data-goto]");
  if (b) openTab(b.dataset.tab || b.dataset.goto);
});

onStart(() => resume(history.state));
onReset(() => { turn++; select("home"); });
