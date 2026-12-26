/* L'assistant du premier démarrage : une étape par <section data-step> de setup.html,
   et dans LEAVE ce qui est vérifié avant de passer à la suivante. */
import { $, each } from "../common/dom.js";
import { LANG, rememberLang, T } from "../common/i18n.js";

const STEPS = ["code", "lang", "account", "music", "downloads", "look", "end"];
let step = "code", info = {};

$("#dots").innerHTML = STEPS.slice(1, -1).map(() => "<li></li>").join("");
const picked = name => (document.querySelector(`input[name="${name}"]:checked`) || {}).value;
const pick = (name, value) => { document.querySelector(`input[name="${name}"][value="${value}"]`).checked = true; };

function show(name) {
  step = name;
  each("[data-step]", s => s.classList.toggle("hidden", s.dataset.step !== name));
  each("#dots li", (d, i) => d.classList.toggle("on", i < STEPS.indexOf(name)));
  $("#back").classList.toggle("hidden", STEPS.indexOf(name) < 2);
  $("#nav").classList.toggle("hidden", name === "end");
  $("#next").textContent = name === "look" ? T`Terminer` : T`Continuer`;
  $("#err").textContent = "";
  const first = document.querySelector(`[data-step="${name}"] input:not([type=radio]):not([type=checkbox])`);
  if (first && first.offsetParent) first.focus();
}
function kindShown() {
  const k = picked("kind");
  each("[data-kind]", x => x.classList.toggle("hidden", x.dataset.kind !== k));
}
each("input[name=kind]", x => x.addEventListener("change", kindShown));

function answers() {
  return { code: $("#code").value.trim(), included: picked("kind") === "included", url: $("#url").value,
           user: $("#user").value, password: $("#pw").value, music: $("#music").value,
           music_sure: $("#sure").checked, downloads: $("#dl").checked, mode: picked("mode"),
           listen: $("#listen").value };
}
async function post(path) {
  let r;
  try {
    r = await fetch("/api/setup/" + path, { method: "POST", body: JSON.stringify(answers()),
      headers: { "X-Lyra": "1", "Content-Type": "application/json" } });
  } catch (e) { throw new Error(T`Lyrathek ne répond pas. Vérifie qu'il est démarré, puis réessaie.`); }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) { const e = new Error(d.error || T`Erreur ${r.status}`); e.step = d.step; throw e; }
  return d;
}
async function loadState() {
  info = await post("state");
  $("#optNew input").disabled = !info.included;
  pick("kind", info.included ? "included" : "existing"); kindShown();
  $("#url").value = info.included ? "" : info.url;
  $("#music").value = info.music; $("#music").disabled = info.music_locked;
  $("#dl").checked = info.downloads; $("#dl").disabled = info.downloads_locked;
  $("#limits").textContent = T`Lyrathek reste lent exprès : ${info.hourly_user} morceaux par heure et par compte, ${info.hourly_total} au total.`;
  pick("mode", "simple");
  $("#listen").value = info.listen || (info.included ? `http://${location.hostname}:4533` : "");
}
const LEAVE = {
  code: async () => { await loadState(); try { sessionStorage.setItem("lyraSetup", $("#code").value.trim()); } catch (e) {} },
  lang: async () => {
    if (picked("lang") === LANG) return;
    rememberLang(picked("lang"));
    try { sessionStorage.setItem("lyraStep", "account"); } catch (e) {}
    location.reload();
    await new Promise(() => {});
  },
  account: async () => {
    if (picked("kind") === "included" && $("#pw").value !== $("#pw2").value) throw new Error(T`Les deux mots de passe sont différents.`);
    await post("account");
    if (picked("kind") === "existing" && !$("#listen").value && !/localhost|127\.0\.0\.1/.test($("#url").value)) $("#listen").value = $("#url").value;
  },
  music: async () => {
    const r = await post("music");
    if (r.doubt && !$("#sure").checked) { $("#sureBox").classList.remove("hidden"); throw new Error(r.doubt); }
  },
  downloads: async () => {},
  look: async () => { await post("finish"); },
};
$("#music").addEventListener("input", () => { $("#sure").checked = false; $("#sureBox").classList.add("hidden"); });
$("#form").addEventListener("submit", async e => {
  e.preventDefault();
  if (step === "end") return;
  $("#err").textContent = ""; $("#next").disabled = true;
  const now = step;
  try {
    await LEAVE[now]();
    show(STEPS[STEPS.indexOf(now) + 1]);
    if (step === "end") waitForLyra();
  } catch (err) {
    if (err.step && err.step !== now) show(err.step);
    if (err.step === "music") $("#sureBox").classList.remove("hidden");
    $("#err").textContent = err.message;
  }
  $("#next").disabled = false;
});
$("#back").addEventListener("click", () => show(STEPS[STEPS.indexOf(step) - 1]));
$("#test").addEventListener("click", async () => {
  const box = $("#testRes");
  $("#test").disabled = true; box.className = "res"; box.textContent = T`Essai en cours…`;
  try {
    const r = await post("test");
    box.className = "res " + (r.ok ? "good" : "warn");
    box.textContent = r.ok ? T`Les téléchargements marchent depuis ce serveur.`
      : T`Les téléchargements sont refusés : ${r.why}. C'est fréquent sur un serveur loué. Le reste de Lyrathek fonctionne.`;
  } catch (err) { box.className = "res warn"; box.textContent = err.message; }
  $("#test").disabled = false;
});
async function waitForLyra() {
  try { sessionStorage.removeItem("lyraSetup"); } catch (e) {}
  for (let i = 0; i < 40; i++) {
    await new Promise(ok => setTimeout(ok, 1500));
    try {
      const r = await fetch("/api/me");
      if (!r.ok) continue;
      const got = await fetch("/api/login", { method: "POST", headers: { "X-Lyra": "1", "Content-Type": "application/json" },
        body: JSON.stringify({ user: $("#user").value.trim(), pass: $("#pw").value }) });
      if (got.status === 502) continue;          /* Navidrome redémarre */
      location.replace("/"); return;
    } catch (e) {}
  }
  $("#endText").textContent = T`Lyrathek met plus de temps que prévu à redémarrer. Regarde son journal, puis ouvre-le.`;
  $("#open").classList.remove("hidden");
}
(async () => {
  pick("lang", LANG);
  const given = new URLSearchParams(location.search).get("code");
  let kept = null, at = null;
  try { kept = sessionStorage.getItem("lyraSetup"); at = sessionStorage.getItem("lyraStep"); sessionStorage.removeItem("lyraStep"); } catch (e) {}
  if (given) history.replaceState(null, "", "/");
  $("#code").value = given || kept || "";
  show("code");
  if (!$("#code").value) return;
  try { await LEAVE.code(); show(at || "lang"); } catch (err) { $("#err").textContent = err.message; }
})();
