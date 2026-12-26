/* Les réglages du compte : langue, présentation, menu, et ce que /api/me dit de la personne */
import { api } from "./common/api.js";
import { $, each, press } from "./common/dom.js";
import { LANG, rememberLang } from "./common/i18n.js";
import { onReset, onStart, session } from "./common/session.js";
import { isTab, openTab } from "./common/tabs.js";
import { refresh } from "./feed/feed.js";
import { limitFiles } from "./feed/uploads.js";

each("[data-lang]", b => {
  press(b, b.dataset.lang === LANG);
  b.addEventListener("click", async () => {
    rememberLang(b.dataset.lang);
    if (session.user) try { await api("/api/prefs", { body: { lang: b.dataset.lang } }); } catch (e) {}
    location.reload();
  });
});

function setMode(mode) {
  document.body.classList.toggle("simple", mode === "simple");
  if (mode === "simple" && isTab("stats")) openTab("feed");     // un onglet du mode complet
  each("[data-mode]", b => press(b, b.dataset.mode === mode));
}
each("[data-mode]", b => b.addEventListener("click", async () => {
  setMode(b.dataset.mode); refresh(true);
  try { await api("/api/prefs", { body: { mode: b.dataset.mode } }); } catch (err) { alert(err.message); }
}));

function showMenu(open) {
  $("#menu").classList.toggle("hidden", !open);
  $("#menuBtn").setAttribute("aria-expanded", open ? "true" : "false");
}
$("#menuBtn").addEventListener("click", e => { e.stopPropagation(); showMenu($("#menu").classList.contains("hidden")); });
document.addEventListener("click", e => { if (!e.target.closest("#menu")) showMenu(false); });
document.addEventListener("keydown", e => {
  if (e.key !== "Escape" || $("#menu").classList.contains("hidden")) return;
  if ($("#menu").contains(document.activeElement)) $("#menuBtn").focus();
  showMenu(false);
});
$("#menu").addEventListener("focusout", e => { if (e.relatedTarget && !e.relatedTarget.closest("#menu,#menuBtn")) showMenu(false); });

/* null si Lyrathek ne répond pas */
export async function loadMe() {
  try {
    const r = await api("/api/me");
    if (!r.shazam) $("#listenBtn").classList.add("hidden");
    each(".plname", x => x.textContent = r.playlist || "Mes demandes");
    $("#relogin").classList.toggle("hidden", !r.relogin);
    $("#plhint").classList.toggle("hidden", !!r.relogin);
    $("#adminTab").classList.toggle("hidden", !r.admin);
    if (r.user) setMode(r.mode);
    /* compte réglé dans une autre langue que la page : on la recharge */
    if (r.user && r.lang && r.lang !== LANG) location.reload();
    limitFiles(r.file_max, r.upload_max_mb);
    return r;
  } catch (e) { return null; }
}

onStart(() => { $("#menuUser").textContent = session.user; loadMe(); });
onReset(() => {
  showMenu(false); $("#menuUser").textContent = "";
  $("#adminTab").classList.add("hidden"); $("#relogin").classList.add("hidden");
  document.body.classList.remove("simple");
});
