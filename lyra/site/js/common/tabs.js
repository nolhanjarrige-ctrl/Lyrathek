/* Les onglets : onTab("nom", f) dit quoi charger à l'ouverture, openTab("nom") ouvre */
import { $, each } from "./dom.js";
import { onReset, onStart } from "./session.js";

const PANES = { feed: "#feedPane", play: "#playPane", recent: "#recentPane", stats: "#statsPane", admin: "#adminPane" };
const loaders = {};
export const onTab = (name, f) => { loaders[name] = f; };
export const isTab = name => $(".tab.on").dataset.tab === name;

function select(name) {
  each(".tab", t => {
    const on = t.dataset.tab === name;
    t.classList.toggle("on", on);
    if (on) { t.setAttribute("aria-current", "page"); $("#pageTitle").textContent = t.textContent.trim(); }
    else t.removeAttribute("aria-current");
  });
  for (const [tab, pane] of Object.entries(PANES)) $(pane).classList.toggle("hidden", tab !== name);
  window.scrollTo(0, 0);
}
export function openTab(name) {
  select(name);
  if (loaders[name]) loaders[name]();
}
each(".tab", t => t.addEventListener("click", () => openTab(t.dataset.tab)));
document.addEventListener("click", e => {                       // un lien vers un onglet, n'importe où dans la page
  const b = e.target.closest("[data-goto]");
  if (b) openTab(b.dataset.goto);
});

onStart(() => { $("#pageTitle").textContent = $(".tab.on").textContent.trim(); });
onReset(() => select("feed"));
