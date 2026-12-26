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
/* Une page : par la barre du haut ou du bas, sinon par le menu de la personne */
const tab = async name => {
  if (!await page.locator(`.tab[data-tab=${name}]:visible`).count()) await page.click("#menuBtn");
  await page.click(`[data-tab=${name}]:visible`); await see(name === "lib" ? "#side" : `#${name}Pane`);
};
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
/* Rien ne dépasse sur le côté, ni de la page ni de son cadre */
const fits = () => page.evaluate(() => [document.documentElement, ...(innerWidth < 1000 ? [] : [document.querySelector("#main")])].every(x => x.scrollWidth <= x.clientWidth));
async function signIn(user) {
  await see("#loginForm");
  await page.fill("#u", user); await page.fill("#p", PASS[user]); await page.click("#loginBtn");
  await see("#app");
}
async function openAlbum(name) {
  await tab("home"); await page.click(`#homePane .card2.album:has-text("${name}") .tile`); await see(`#libBody h1:has-text("${name}")`); await see(".song");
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
    check("l'accueil", await visible("#homePane") && /^Bon(jour|soir) Ana$/.test(await text("#pageTitle")));
    await page.reload(); await see("#app"); check("toujours connectée", await text("#menuUser") === "ana");
  },
  async onglets() {
    await signIn("ana");
    for (const [name, title] of [["recent", "Mes ajouts"], ["stats", "Statistiques"], ["admin", "Admin"], ["help", "Aide et application"], ["feed", "Demandes"]]) {
      await tab(name); check(title, await text("#pageTitle") === title);
      check("un seul écran", await page.locator("[id$=Pane]:visible").count() === 1);
    }
    await tab("admin"); await see("#upBox"); await see("#dlBox"); await see("#styleBox [data-style='1']"); await see("#bkBox"); await see("#invNew"); await see("#orName");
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
    await page.reload(); await see("#app"); check("file gardée", await player(m => m.queue.list.length === 9));
    await page.route("**/api/music/stream*", r => r.fulfill({ status: 404, body: "" }));
    await page.click("#now [data-pp]"); await until("erreur de lecture dite", () => page.textContent("#nowErr"));
    errors.length = 0;                                          // les 404 voulus
  },
  async bibliotheque() {
    await signIn("ana"); await openAlbum("Soir");
    await page.click(".song:nth-child(1) [data-star]"); await see(".song:nth-child(1) .lit");
    await page.click("#side .starred .spick"); await see('#libBody .song:has-text("Soir 1")');
    await page.click(".song [data-star]"); await page.waitForTimeout(300);
    await page.goBack(); await see('#libBody h1:has-text("Soir")'); await page.goForward(); await until("plus de favori", async () => !await page.locator("#libBody .song").count());
    // Une pochette se joue sans l'ouvrir, puis se met en pause ; elle est en doré partout
    await tab("home"); await page.hover("#homePane .card2.album"); await page.click("#homePane .card2.album .pb");
    await until("ça joue", () => player(m => !m.audio.paused && m.queue.source.startsWith("album:")));
    check("en doré", await visible(".card2.on") && await visible("#side .line.on"));
    await page.click("#homePane .card2.album .pb"); await until("pause", () => player(m => m.audio.paused));
    // La bibliothèque de gauche
    await page.click("[data-chip=artists]"); await until("les artistes", async () => await page.locator("#sideList .line").count() === 2 && await visible("#sideList .artist"));
    await page.click("[data-chip=artists]"); await see('#sideList :text("Liste de ana")');
    await page.click('#homePane [data-go=newest]'); await see("#libBody .tiles"); check("titre", await text("#pageTitle") === "Derniers ajouts");
  },
  async recherche() {
    await signIn("ana"); const added = [];
    await page.route("**/api/suggest*", r => r.fulfill({ json: { q: "", words: ["introuvable live"], items: [{ type: "song", title: "Midi en été", artist: "Zoé", videoId: "v1" }] } }));
    await page.route("**/api/pick", r => { added.push(r.request().postDataJSON()); return r.fulfill({ json: { ok: true } }); });
    await page.fill("#text", "midi"); await see("[data-found]"); await see("[data-add-n]");
    await page.click("[data-add-n]"); await until("demandé", async () => added.length === 1 && /Demandé/.test(await text("[data-add-n]")));
    await page.click("[data-add-n]"); await page.click("[data-found]"); await until("ça joue", () => player(m => m.current().title.startsWith("Midi")));
    check("une seule demande", added.length === 1); check("liste fermée", !await visible("#sugg"));
    // Entrée montre tout, sans rien demander ; la page suivante vide la barre
    await page.focus("#text"); await page.keyboard.press("Enter"); await until("résultats", async () => await page.locator("#libBody .song").count() === 3);
    await see("#toAdd [data-add-n]"); await tab("feed"); check("barre vidée", !await page.inputValue("#text"));
    await page.goBack(); await until("retour à la recherche", async () => await page.inputValue("#text") === "midi" && await page.locator("#libBody .song").count() === 3);
    // Un nom inconnu : des mots proposés, et la demande
    const sent = []; await page.route("**/api/send", r => { sent.push(r.request().postDataJSON().text); return r.fulfill({ json: { ok: true } }); });
    await page.fill("#text", "introuvable"); await see("[data-word]"); await page.keyboard.press("Escape"); check("propositions fermées", !await visible("#sugg"));
    await page.keyboard.press("Enter"); await page.click("#toAdd [data-ask]"); await until("envoyé", () => sent.join() === "introuvable"); await see("#feedPane");
  },
  async telephone() {
    await page.setViewportSize({ width: 390, height: 800 }); await signIn("ana");
    check("sans lecteur", !await visible("#now")); check("ni barre", !await visible("#searchBar") && !await visible("#side"));
    await tab("lib"); await see('#side :text("Liste de ana")'); check("un seul écran", !await visible("#main"));
    await page.click("#side .line.album .spick"); await see(".song"); await page.click(".song .spick"); await see("#now");
    await page.goBack(); await see("#side");
    await tab("search"); await see("#searchBar"); check("conseils", await visible(".tips"));
    await page.fill("#text", "soir"); await see("[data-found]"); await page.keyboard.press("Enter"); await until("résultats", async () => await page.locator("#libBody .song").count() === 4);
    check("barre toujours là", await visible("#searchBar"));
    // Là où on était, en revenant
    await tab("home"); await page.evaluate(() => scrollTo(0, 300)); await page.waitForTimeout(100); const y = await page.evaluate(() => scrollY);
    await page.evaluate(() => document.querySelector("#homePane .card2.album .tile").click()); await see(".song"); await page.goBack(); await see("#homePane");
    await until("même hauteur", async () => y > 0 && await page.evaluate(() => scrollY) === y);
    // Agrandie, la page de la bibliothèque laisse la place à l'accueil
    await tab("lib"); await page.setViewportSize({ width: 1200, height: 800 }); await see("#homePane");
  },
  async simple() {
    await signIn("bob"); await tab("stats"); const stats = async () => { await page.click("#menuBtn"); const is = await visible("#menu [data-tab=stats]"); await page.click("#menuBtn"); return is; };
    await page.click("#menuBtn"); check("pas d'Admin", !await visible("#adminTab")); await page.click("[data-mode=simple]"); await see("#homePane"); await page.keyboard.press("Escape"); check("menu fermé", !await visible("#menu"));
    check("sans statistiques", !await stats());
    await page.reload(); await see("#app"); await until("gardé", async () => !await stats());
    await page.click("#menuBtn"); await page.click("[data-mode=full]"); await see("#menu [data-tab=stats]");
    await Promise.all([page.waitForEvent("load"), page.click("#menu [data-lang=en]")]);
    await see("#app"); check("anglais", /Library/i.test(await text("#side h2")));
    await page.click("#menuBtn"); await Promise.all([page.waitForEvent("load"), page.click("#menu [data-lang=fr]")]);
  },
  async depart() {
    await signIn("ana"); await openAlbum("Matin"); await page.click(".song .spick"); await see("#now");
    await tab("help"); await page.click("#keyBtn"); await see("#keyBox"); const key = await page.inputValue("#keyVal");
    await tab("stats"); await see("#stPeriod button"); await tab("feed");
    await page.route("**/api/suggest*", r => r.fulfill({ json: { q: "x", words: [], items: [] } }));
    await tab("admin"); await see("#invNew"); await page.fill("#invNote", "note secrète"); await page.fill("#text", "matin"); await see("[data-found]");
    // Une réponse encore en route au moment du départ
    let free; const late = new Promise(ok => { free = ok; }), slow = async r => { await late; await r.fulfill({ json: { mine: [{ pid: "1", name: "Liste tardive" }], followed: [] } }); };
    await page.route("**/api/playlists", slow); await tab("recent"); await tab("admin");
    await page.click("#menuBtn"); await page.click("#logout"); await see("#login");
    const left = () => page.evaluate(() => document.body.innerHTML + [...document.querySelectorAll("input,textarea")].map(x => x.value).join("\n"));
    let all = await left();
    for (const x of ["Liste de ana", "Matin", "matin", key, "note secrète", ">ana<", "Ana"]) check("reste après le départ : " + x, !all.includes(x));
    check("son coupé", await player(m => m.audio.paused && !m.queue.list.length));
    await signIn("bob");
    check("l'accueil s'ouvre", await visible("#homePane") && await page.getAttribute(".rnd", "aria-current") === "page");
    await page.unroute("**/api/playlists", slow); free(); await page.waitForTimeout(500);
    check("réponse tardive ignorée", !(await left()).includes("Liste tardive"));
    check("rien en lecture", !await player(m => m.current()));
    for (const name of ["feed", "recent", "stats", "help"]) { await tab(name); await page.waitForTimeout(400); }
    all = await left(); check("rien d'ana chez bob", !all.includes("Liste de ana") && !all.includes(key));
    check("clé à demander", await visible("#keyBtn"));
    await tab("home"); await see('#homePane :text("Liste de bob")');
    for (let k = 0; k < 6; k++) { await page.goBack(); await page.waitForTimeout(150); }
    check("l'historique d'ana ne sert pas", await visible("#homePane") && !(await left()).includes("Matin 1"));
    // Connexion finie côté serveur : même ménage
    await context.clearCookies(); await tab("recent"); await see("#login");
    errors.length = 0;                                          // les 401 voulus
  },
  async largeurs() {
    await signIn("ana");
    for (const width of [320, 390, 1000, 2560]) {
      await page.setViewportSize({ width, height: 800 });
      for (const name of ["home", "feed", "recent", "stats", "admin", "help", ...(width < 1000 ? ["search", "lib"] : [])]) {
        await tab(name); await page.waitForTimeout(300);
        check(`${name} dépasse à ${width}`, await fits());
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
  async tags() {
    page.on("dialog", d => d.accept());
    await signIn("ana"); await tab("admin"); await page.click("[data-tags=scan]"); await see(".fixrow");
    check("deux morceaux", await page.locator(".fixrow").count() === 2 && /Midi \(Lyrics\)\s*→\s*Midi/.test(await text(".fixes")));
    await page.uncheck('.fixrow:has-text("Soir") input'); check("un seul coché", /\(1\)/.test(await text("[data-tags=apply]")));
    await page.click("[data-tags=none], [data-tags=all]"); check("tout coché", /\(2\)/.test(await text("[data-tags=apply]")));
    await page.uncheck('.fixrow:has-text("Soir") input'); await page.click("[data-tags=apply]"); await see("[data-tags=undo]");
    check("un reste", await page.locator(".fixrow").count() === 1 && /Soir/.test(await text(".fixes")));
    await page.click("[data-tags=undo]"); await until("annulé", async () => await page.locator(".fixrow").count() === 2);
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
    Object.assign(SCENARIOS, require("./usage.js")({ page, context, BASE, check, see, visible, text, tab, from, player, until, fits, signIn, openAlbum, errors }));
    await page.goto(BASE + "/"); await SCENARIOS[NAME]();
    check("erreurs dans la page : " + errors.join(" | "), !errors.length);
  } finally { await browser.close(); }
})().catch(e => { console.error(e.stack); process.exit(1); });
