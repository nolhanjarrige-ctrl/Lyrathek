/* Un scénario joué dans un vrai navigateur : node site.js <adresse> <scénario>.
   Chaque attente qui échoue arrête tout avec son nom. */
const { chromium } = require("playwright");
const [, , BASE, NAME] = process.argv;
const PASS = { ana: "motdepasse-ana", bob: "motdepasse-bob" };

let page, context;
const errors = [];
function check(name, ok) { if (!ok) throw new Error("raté : " + name); }
const see = selector => page.waitForSelector(selector, { state: "visible" });
const visible = selector => page.locator(selector).first().isVisible();
const text = selector => page.textContent(selector);
const tab = async name => { await page.click(`.tab[data-tab=${name}]`); await see(`#${name}Pane`); };
/* Un module de la page, le même exemplaire que celui qu'elle utilise */
const from = (path, f, arg) => page.evaluate(async ([path, f, arg]) => {
  const main = document.querySelector("script[type=module]").src;
  return new Function("m", "arg", "return (" + f + ")(m, arg)")(await import(main.replace("main.js", path)), arg);
}, [path, f.toString(), arg]);
const player = f => from("player/player.js", f);
const until = async (name, f) => {
  for (let i = 0; i < 50; i++) { if (await f()) return; await page.waitForTimeout(100); }
  check(name, false);
};
async function signIn(user) {
  await see("#loginForm");
  await page.fill("#u", user); await page.fill("#p", PASS[user]); await page.click("#loginBtn");
  await see("#app");
}
async function openAlbum(name) {
  await tab("play"); await page.click("[data-lib=albums]"); await page.click(`.tile:has-text("${name}")`); await see(".song");
}

const SCENARIOS = {
  async connexion() {
    check("page d'accueil", await visible("#login") && !await visible("#app"));
    await page.click("[data-auth=signup]"); check("inscription", await visible("#signupForm"));
    await page.click("[data-auth=login]");
    await page.click(".ostab[data-os=and]"); check("guide Android", await visible("[data-pane=and]") && !await visible("[data-pane=pc]"));
    await see("#srvQr img");
    await page.fill("#u", "ana"); await page.fill("#p", "faux"); await page.click("#loginBtn");
    await until("mot de passe refusé", async () => /incorrect/.test(await text("#loginErr")));
    errors.length = 0;                                          // le 401 attendu, dans la console
    await signIn("ana");
    check("onglet Demander", await visible("#feedPane") && await text("#pageTitle") === "Demander");
    await page.reload(); await see("#app"); check("toujours connectée", await text("#menuUser") === "ana");
  },
  async onglets() {
    await signIn("ana");
    for (const [name, title] of [["play", "Écouter"], ["recent", "Mes ajouts"], ["stats", "Stats"], ["admin", "Admin"], ["feed", "Demander"]]) {
      await tab(name); check(title, await text("#pageTitle") === title);
      check("un seul écran", await page.locator("[id$=Pane]:visible").count() === 1);
    }
    await tab("admin"); await see("#upBox"); await see("#dlBox"); await see("#bkBox"); await see("#invNew"); await see("#orName");
    await page.click("#invNew"); await see(".newinv"); page.once("dialog", d => d.accept());
    await page.click("[data-inv-revoke]"); await until("invitation retirée", async () => !await visible("[data-inv-revoke]"));
    await tab("stats"); await see("#stPeriod button");
  },
  async lecture() {
    await signIn("ana"); await openAlbum("Matin");
    await page.click(".song:nth-child(2) .spick"); await see("#now");
    await until("ça joue", () => player(m => !m.audio.paused && m.audio.currentTime > 0));
    check("le bon morceau", await text("#now [data-now=title]") === "Matin 2");
    await page.click("#now [data-next]"); await until("suivant", async () => await text("#now [data-now=title]") === "Matin 3");
    await page.click("#now [data-prev]"); await until("précédent", async () => await text("#now [data-now=title]") === "Matin 2");
    await until("prêt", () => player(m => m.audio.readyState > 2));
    const bar = await page.locator("#now .seek").boundingBox();
    await page.mouse.click(bar.x + bar.width / 2, bar.y + bar.height / 2);
    await until("avancer", () => player(m => m.audio.currentTime > 8 && m.audio.currentTime < 14));
    await page.click("#now [data-queue]"); check("file de lecture", await page.locator("#queue .song").count() === 9);
    await page.click("#sheet .play.big"); await until("pause", () => player(m => m.audio.paused));
    await page.click("#rep"); await page.click("#shuf"); check("mélangé", await player(m => m.queue.base.length === 9 && m.queue.repeat === "all"));
    await page.keyboard.press("Escape"); check("panneau fermé", !await visible("#sheet"));
    await page.reload(); await see("#now"); check("file gardée", await player(m => m.queue.list.length === 9));
    await page.route("**/api/music/stream*", r => r.fulfill({ status: 404, body: "" }));
    await page.click("#now [data-pp]"); await until("erreur de lecture dite", () => page.textContent("#nowErr"));
    errors.length = 0;                                          // les 404 voulus
  },
  async bibliotheque() {
    await signIn("ana"); await openAlbum("Soir");
    await page.click(".song:nth-child(1) [data-star]"); await see(".song:nth-child(1) .lit");
    await page.click("[data-lib=starred]"); await see('.song:has-text("Soir 1")');
    await page.click(".song [data-star]"); await page.waitForTimeout(300); await page.click("[data-lib=home]");
    await see('.tile:has-text("Liste de ana")');
    await page.click("[data-lib=starred]"); await until("plus de favori", async () => !await page.locator("#libBody .song").count());
    await page.fill("#libQ", "midi"); await until("recherche", async () => await page.locator("#libBody .song").count() === 3);
    await page.goBack(); await until("retour", async () => await page.inputValue("#libQ") === "");
    await page.route("**/api/suggest*", r => r.fulfill({ json: { q: "introuvable", words: ["introuvable live"], items: [] } }));
    await page.fill("#libQ", "introuvable"); await page.click("[data-ask]");
    check("demander", await visible("#feedPane") && await page.inputValue("#text") === "introuvable");
    await see("#sugg .row"); await page.keyboard.press("Escape"); check("propositions fermées", !await visible("#sugg"));
  },
  async simple() {
    await signIn("bob"); await tab("stats");
    await page.click("#menuBtn"); await page.click("[data-mode=simple]");
    await until("mode simple", async () => !await visible(".tab[data-tab=stats]") && await visible("#feedPane"));
    await page.reload(); await see("#app"); await until("gardé", async () => !await visible(".tab[data-tab=stats]"));
    await page.click("#menuBtn"); await page.click("[data-mode=full]"); await until("mode complet", () => visible(".tab[data-tab=stats]"));
    await Promise.all([page.waitForEvent("load"), page.click("#menu [data-lang=en]")]);
    await see("#app"); check("anglais", await text("#pageTitle") === "Request" || !/Demander/.test(await text(".nav")));
    await page.click("#menuBtn"); await Promise.all([page.waitForEvent("load"), page.click("#menu [data-lang=fr]")]);
  },
  async depart() {
    await signIn("ana"); await openAlbum("Matin"); await page.click(".song .spick"); await see("#now");
    await page.fill("#libQ", "mati"); await until("recherche", async () => await page.locator("#libBody .song").count() === 9);
    await tab("recent"); await page.click("#keyBtn"); await see("#keyBox"); const key = await page.inputValue("#keyVal");
    await tab("stats"); await see("#stPeriod button"); await tab("feed");
    await page.route("**/api/suggest*", r => r.fulfill({ json: { q: "x", words: [], items: [] } }));
    await page.fill("#text", "texte secret");
    await tab("admin"); await see("#invNew"); await page.fill("#invNote", "note secrète");
    // Une réponse encore en route au moment du départ
    let free; const late = new Promise(ok => { free = ok; }), slow = async r => { await late; await r.fulfill({ json: { mine: [{ pid: "1", name: "Liste tardive" }], followed: [] } }); };
    await page.route("**/api/playlists", slow); await tab("recent"); await tab("admin");
    await page.click("#menuBtn"); await page.click("#logout"); await see("#login");
    const left = () => page.evaluate(() => document.body.innerHTML + [...document.querySelectorAll("input,textarea")].map(x => x.value).join("\n"));
    let all = await left();
    for (const x of ["Liste de ana", "Matin", key, "texte secret", "note secrète", "mati\n", ">ana<"]) check("reste après le départ : " + x, !all.includes(x));
    check("son coupé", await player(m => m.audio.paused && !m.queue.list.length));
    await signIn("bob");
    check("Demander s'ouvre", await visible("#feedPane") && await page.locator(".tab.on").getAttribute("data-tab") === "feed");
    await page.unroute("**/api/playlists", slow); free(); await page.waitForTimeout(500);
    check("réponse tardive ignorée", !(await left()).includes("Liste tardive"));
    check("pas d'onglet Admin", !await visible("#adminTab") && !await visible("#now"));
    for (const name of ["play", "recent", "stats"]) { await tab(name); await page.waitForTimeout(400); }
    all = await left(); check("rien d'ana chez bob", !all.includes("Liste de ana") && !all.includes(key) && !await page.inputValue("#libQ"));
    await tab("recent"); check("clé à demander", await visible("#keyBtn"));
    await tab("play"); await see('.tile:has-text("Liste de bob")');
    await page.goBack(); await page.waitForTimeout(400); check("l'historique d'ana ne sert pas", !await page.inputValue("#libQ"));
    // Connexion finie côté serveur : même ménage
    await context.clearCookies(); await tab("recent"); await see("#login");
    errors.length = 0;                                          // les 401 voulus
  },
  async largeurs() {
    await signIn("ana");
    for (const width of [320, 390, 1000, 2560]) {
      await page.setViewportSize({ width, height: 800 });
      for (const name of ["feed", "play", "recent", "stats", "admin"]) {
        await tab(name); await page.waitForTimeout(300);
        check(`${name} dépasse à ${width}`, await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      }
    }
  },
  /* Lyrathek mis à jour entre la page et ses modules : la page se recharge toute seule */
  async version() {
    let old = true;
    await page.route(BASE + "/", async r => {
      const got = await r.fetch(); let body = await got.text();
      if (old) body = body.replace(/\/f\/[0-9a-f]{12}\//g, "/f/000000000000/");
      old = false; await r.fulfill({ response: got, body });
    });
    await page.goto(BASE + "/"); check("page incomplète", await page.evaluate(() => !getComputedStyle(document.body).getPropertyValue("--bg")));
    await page.waitForEvent("load"); await see("#login"); await see("#loginForm");
    check("feuilles de style", await page.evaluate(() => getComputedStyle(document.body).backgroundColor) === "rgb(18, 19, 21)");
    errors.length = 0;                                          // les fichiers absents, voulus
  },
  async assistant() {
    await see("[data-step=code]"); check("feuille de style", await page.evaluate(() => getComputedStyle(document.querySelector(".card")).borderRadius) === "8px");
    await page.fill("#code", "faux"); await page.click("#next"); await until("code refusé", () => page.textContent("#err"));
    errors.length = 0;
    await page.goto(BASE + "/?code=" + process.env.SETUP_CODE); await see("[data-step=lang]");
    await page.check("[name=lang][value=en]"); await page.click("#next");
    await see("[data-step=account]"); check("anglais", await text("#next") === "Continue");
  },
};

(async () => {
  const browser = await chromium.launch({ args: ["--autoplay-policy=no-user-gesture-required",
    "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"] });
  context = await browser.newContext({ viewport: { width: 1280, height: 850 }, locale: "fr-FR" });
  context.setDefaultTimeout(6000);
  page = await context.newPage();
  page.on("pageerror", e => errors.push(e.message));
  page.on("console", m => m.type() === "error" && !m.location().url.includes("/api/music/cover") && errors.push(m.text() + " " + m.location().url));
  try {
    Object.assign(SCENARIOS, require("./usage.js")({ page, context, BASE, check, see, visible, text, tab, from, player, until, signIn, openAlbum, errors }));
    await page.goto(BASE + "/"); await SCENARIOS[NAME]();
    check("erreurs dans la page : " + errors.join(" | "), !errors.length);
  } finally { await browser.close(); }
})().catch(e => { console.error(e.stack); process.exit(1); });
