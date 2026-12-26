/* Les gestes de tous les jours et leurs cas limites, joués par site.js qui donne ses outils. */
module.exports = ({ page, context, BASE, check, see, visible, text, tab, from, player, until, fits, signIn, openAlbum, errors }) => {
  const bot = (id, more = {}) => ({ id, ts: 1.8e9, kind: "bot", text: "message " + id, buttons: [], ...more });
  /* Le fil vient d'ici, pas du serveur ; show(messages) le remplace */
  async function fakeFeed() {
    let items = [];
    await page.route("**/api/feed", r => r.fulfill({ json: { items, queue: { running: false, waiting: 0 } } }));
    return async list => { items = list; await from("feed/feed.js", m => m.refresh(true)); };
  }
  const active = () => page.evaluate(() => document.activeElement.id || document.activeElement.className);

  return {
    async melange() {
      await signIn("ana"); await openAlbum("Matin");
      const firsts = new Set();
      for (let k = 0; k < 14; k++) { await page.click("[data-mix]"); firsts.add(await player(m => m.current().id)); }
      check("le premier morceau change aussi", firsts.size > 2);
      // L'ordre d'origine survit à un rechargement, et un morceau peut être deux fois dans la file
      await page.reload(); await see("#now"); await page.click("#now [data-queue]");
      check("toujours mélangé", await page.getAttribute("#shuf", "aria-pressed") === "true");
      await page.click("#shuf"); check("ordre d'origine", await player(m => m.queue.list.map(s => s.id).join() === [1, 2, 3, 4, 5, 6, 7, 8, 9].map(n => "al1-" + n).join()));
      check("le double garde sa place", await player(m => {
        m.playList(m.queue.list.slice(0, 3), 0); m.enqueue(m.queue.list[0]); m.playAt(3); m.shuffle(true); m.shuffle(false);
        return m.queue.i === 3;
      }));
    },
    async envoi() {
      await signIn("ana"); const show = await fakeFeed(); await show([]);
      const sent = [];
      await page.route("**/api/suggest*", r => r.fulfill({ json: { q: "", words: [], items: [] } }));
      await page.route("**/api/send", async r => { sent.push(r.request().postDataJSON().text); await new Promise(ok => setTimeout(ok, 500)); await r.fulfill({ json: { ok: true } }); });
      await page.fill("#text", "https://a.test/1"); await page.press("#text", "Enter"); await page.press("#text", "Enter");
      await page.fill("#text", "la suite"); await page.waitForTimeout(900);
      check("un seul envoi", sent.join() === "https://a.test/1"); check("la suite reste", await page.inputValue("#text") === "la suite");
      await page.fill("#text", "https://a.test/2"); await page.press("#text", "Enter"); await until("vidé après l'envoi", async () => await page.inputValue("#text") === "");
      // La limite d'un extrait est celle du serveur (1 Mo ici)
      let said = ""; page.once("dialog", d => { said = d.message(); d.accept(); });
      await page.setInputFiles("#file", { name: "a.mp4", mimeType: "video/mp4", buffer: Buffer.alloc(1100000) }); await until("limite dite", () => said);
      check("limite du serveur : " + said, said.includes("(1 Mo max)"));
      // Un lien partagé, ou l'adresse d'un autre site : la personne envoie elle-même
      sent.length = 0; await page.goto(BASE + "/partage?text=" + encodeURIComponent("https://youtu.be/abc")); await see("#app");
      await until("texte proposé", async () => await page.inputValue("#text") === "https://youtu.be/abc"); await page.waitForTimeout(400);
      check("rien ne part seul", !sent.length); check("prêt à envoyer", await active() === "text" && !new URL(page.url()).search);
      await page.keyboard.press("Enter"); await until("envoyé à la main", () => sent.length === 1);
    },
    async fil() {
      await signIn("ana"); const show = await fakeFeed(); await tab("feed");
      // Seulement les réponses utiles : ni les étapes, ni les arrivées, et dix au plus
      const question = id => bot(id, { choice: true, pid: id, buttons: [{ text: "", data: `pk:${id}:0`, cand: { title: "Titanium (feat. Sia)", artist: "b" } }, { text: "Aucun", data: `no:${id}`, cand: null }] });
      await show([...Array.from({ length: 20 }, (_, i) => bot("w" + i)), bot("s1", { step: true, text: "Je cherche…" }), bot("s2", { arrival: true, text: "Disponible" }), bot("x1", { kind: "me", text: "Titre \u{1F3B6} de moi" }), question("q1"), question("q2")]);
      check("dix réponses", await page.locator("#log .msg").count() === 10); check("sans les étapes", !/cherche|Disponible/.test(await text("#log")));
      check("les émojis de la personne restent", (await text("#log .msg.me")).includes("\u{1F3B6}"));
      check("le nombre à choisir", await text(".req .count") === "2" && await page.locator("#feed .ask").count() === 2);
      check("la question", (await text("#feed .ask b")).startsWith("Titanium") && !(await text("#feed .ask b")).includes("Sia"));
      // Une arrivée se voit tout de suite dans la bibliothèque de gauche
      const read = page.waitForRequest("**/api/music/home*"); await show([bot("s3", { arrival: true, text: "Disponible" })]); await read;
      // Un son inconnu : on attend un indice, avec ou sans versions proches
      await show([{ ...question("h1"), hint: true, text: "Le plus proche :\nÉcris ce que tu sais" }, { ...question("h2"), hint: true, text: "Pas reconnu.\nÉcris ce que tu sais", buttons: [{ text: "Aucun", data: "no:h2", cand: null }] }]);
      check("deux indices", /bonne version/.test(await text("#feed")) && await page.locator("#feed .ask .hint").count() === 2);
      check("le champ dit quoi écrire", (await page.getAttribute("[data-fix=h1]", "placeholder")).includes("indice"));
      await show([{ ...question("h3"), buttons: [0, 1, 2].map(k => ({ text: "", data: `pk:h3:${k}`, cand: { title: "Titanium (feat. Sia)", artist: "David Guetta" } })) }]);
      for (const width of [1100, 1360, 2560]) { await page.setViewportSize({ width, height: 900 }); check(`noms lisibles à ${width}`, await page.locator("#feed .cand .t").first().evaluate(x => x.getBoundingClientRect().width) > 80); }
      // Corriger avec Entrée, une seule fois
      let fixes = 0; await page.route("**/api/correct", r => { fixes++; return r.fulfill({ json: {} }); });
      await show([question("z")]);
      await page.fill("[data-fix]", "Artiste - Titre"); await page.press("[data-fix]", "Enter"); await until("corrigé", () => fixes === 1);
      // Liens : ni émoji ni ponctuation dedans, et rien de ce qui est écrit ne devient du HTML
      const html = await from("common/dom.js", m => m.linkify('(https://a.test/x), https://b.test/\u2705"onmouseover=1 <img src=x onerror=1>', h => h.replace("\u2705", "?")));
      check("lien entre parenthèses", html.startsWith('(<a href="https://a.test/x" ') && html.includes("</a>), "));
      check("lien avec émoji", html.includes('href="https://b.test/\u2705&quot;onmouseover=1"') && !html.includes("<img"));
      // Une seule relecture à la fois, même relancée pendant une réponse lente
      await page.unroute("**/api/feed"); let reads = 0;
      await page.route("**/api/feed", async r => { reads++; await new Promise(ok => setTimeout(ok, 400)); await r.fulfill({ json: { items: [], queue: { running: true } } }); });
      for (let k = 0; k < 3; k++) { await from("feed/feed.js", m => m.startPoll()); await page.waitForTimeout(1600); }
      check("en cours", await visible("#nowBox")); await page.waitForTimeout(600); reads = 0; await page.waitForTimeout(4700); check("une seule boucle : " + reads, reads <= 2);
    },
    async erreurs() {
      await signIn("ana"); await openAlbum("Midi");
      const heights = () => page.evaluate(() => [document.querySelector("#now").offsetHeight, document.querySelector("#barErr").offsetHeight]);
      await page.click(".song .spick"); await until("ça joue", () => player(m => m.audio.currentTime > 0)); const [low] = await heights();
      // Une coupure au milieu reprend où on en était
      await page.route("**/api/music/song*", async r => { await new Promise(ok => setTimeout(ok, 500)); await r.fulfill({ json: { songs: [] } }); });
      await player(m => { m.seek(9); }); await until("avancé", () => player(m => m.audio.currentTime > 9));
      await player(m => m.audio.dispatchEvent(new Event("error"))); await until("reprend", () => player(m => m.audio.readyState > 2 && !m.audio.paused));
      check("au même endroit", await player(m => m.audio.currentTime > 8));
      // Un autre morceau choisi pendant qu'on cherche la raison de l'erreur
      await player(m => { m.audio.dispatchEvent(new Event("error")); m.playAt(1); }); await page.waitForTimeout(900);
      check("le choix reste", await player(m => m.queue.i === 1)); check("sans message", !await visible("#barErr"));
      // Rien ne se lit : dit dans la barre, panneau fermé
      await page.route("**/api/music/stream*", r => r.fulfill({ status: 404, body: "" }));
      await player(m => m.playAt(2)); await see("#barErr");
      check("message : " + await text("#barErr"), /^Midi 3.*ne peut pas être lu/.test(await text("#barErr")));
      const [high, line] = await heights(); check("la barre s'agrandit", high === low + 32 && line === 32);
      await page.setViewportSize({ width: 390, height: 800 }); check("commandes visibles", await visible("#now [data-pp]") && await visible("#barErr") && await fits());
      await page.unroute("**/api/music/stream*"); await page.click("#now [data-pp]"); await page.waitForTimeout(1000);
      check("le temps de lire", await visible("#barErr")); await page.waitForTimeout(6000); check("puis s'efface", !await visible("#barErr"));
      errors.length = 0;                                        // les 404 voulus
    },
    async barre() {
      await signIn("ana"); await openAlbum("Matin"); await page.click(".song .spick"); await until("prêt", () => player(m => m.audio.readyState > 2));
      await page.click("#now [data-pp]"); await until("pause", () => player(m => m.audio.paused));
      const bar = await page.locator("#now .seek").boundingBox(), value = await page.inputValue("#now .seek");
      const x = bar.x + 7 + (bar.width - 14) * value / 1000, y = bar.y + bar.height / 2;
      await page.mouse.move(x, y); await page.mouse.down(); await page.mouse.move(x + 90, y, { steps: 3 }); await page.mouse.move(x, y, { steps: 3 }); await page.mouse.up();
      await page.click("#now [data-pp]"); const before = await page.inputValue("#now .seek");
      await until("le temps avance encore", async () => +await page.inputValue("#now .seek") > +before + 20);
      // Une page lente ne prend pas la place de celle ouverte après elle
      await page.route("**/api/music/artists*", async r => { await new Promise(ok => setTimeout(ok, 500)); await r.continue(); });
      await tab("home"); await page.click("#homePane [data-go=artists]"); await tab("home"); await page.click('#homePane .card2.album:has-text("Soir") .tile');
      await page.waitForTimeout(900); check("album ouvert", await text("#libBody h1") === "Soir");
    },
    async clavier() {
      await page.focus("#u"); await page.keyboard.type("ana"); await page.keyboard.press("Tab"); await page.keyboard.type("motdepasse-ana"); await page.keyboard.press("Enter");
      await see("#app"); check("page dite", await page.getAttribute(".rnd", "aria-current") === "page");
      // Le menu s'ouvre, se parcourt et rend la place
      await page.focus("#menuBtn"); await page.keyboard.press("Enter"); await page.keyboard.press("Tab"); check("dans le menu", await page.evaluate(() => !!document.activeElement.closest("#menu")));
      await page.keyboard.press("Escape"); check("retour au bouton", await active() === "menuBtn" && !await visible("#menu"));
      // Propositions
      await page.route("**/api/suggest*", r => r.fulfill({ json: { q: "ma", words: ["matin"], items: [{ type: "artist", name: "Mado" }] } }));
      await page.route("**/api/music/search*", r => r.fulfill({ json: { songs: [], albums: [], artists: [] } }));
      await page.focus("#text"); await page.keyboard.type("ma"); await see("#sugg [data-add-n]"); await page.keyboard.press("ArrowDown"); await page.keyboard.press("ArrowDown");
      const on = await page.getAttribute("#text", "aria-activedescendant");
      check("proposition dite", await page.getAttribute("#" + on, "aria-selected") === "true" && (await text("#" + on)).includes("Mado")); await page.keyboard.press("Escape");
      // Écouter : ouvrir un album, lancer, mettre en favori, avancer, ouvrir la file
      await page.focus(".rnd"); await page.keyboard.press("Enter");
      await see('.tile:has-text("Matin")'); await page.focus('.tile:has-text("Matin")'); await page.keyboard.press("Enter"); await see(".song");
      await page.focus(".song .spick"); await page.keyboard.press("Enter"); await until("ça joue", () => player(m => m.audio.currentTime > 0));
      await page.focus(".song [data-star]"); await page.keyboard.press("Enter"); await see(".song .lit");
      check("le cœur garde la place", await page.evaluate(() => document.activeElement.matches(".song [data-star].lit"))); await page.keyboard.press("Enter");
      await page.focus("#now .seek"); await page.keyboard.press("ArrowRight"); await until("5 secondes", () => player(m => m.audio.currentTime > 5));
      await page.focus("#now [data-queue]"); await page.keyboard.press("Enter"); await see("#sheet"); await page.keyboard.press("Escape");
      check("la place est rendue", await page.evaluate(() => document.activeElement.matches("[data-queue]")));
      // Le micro : une vraie boîte de dialogue
      let clips = 0; await page.route("**/api/listen", r => { clips++; return r.fulfill({ json: {} }); });
      const listen = () => page.evaluate(() => document.querySelector("#listenBtn").click());
      await listen(); await see("#rec"); check("foyer dans l'écoute", await active() === "recStop"); check("lecture arrêtée", await player(m => m.audio.paused));
      await page.keyboard.press("Escape"); await page.waitForTimeout(400); check("écoute annulée", !await visible("#rec") && !clips);
      await listen(); await see("#rec"); await page.waitForTimeout(1200); await page.keyboard.press("Enter"); await until("extrait envoyé", async () => clips === 1 && !await visible("#rec"));
      // Chaque commande a un nom
      for (const name of ["home", "feed", "recent", "stats", "admin", "help"]) {
        await tab(name); await page.waitForTimeout(400); if (name === "help") { await page.click("#keyBtn"); await see("#keyBox"); }
        const mute = await page.evaluate(() => [...document.querySelectorAll("button,a[href],input,select,textarea")].filter(x => x.offsetWidth)
          .filter(x => !(x.ariaLabel || x.title || x.placeholder || x.labels?.length || x.matches("button,a") && x.textContent.trim())).map(x => x.outerHTML.slice(0, 90)));
        check(`sans nom dans ${name} : ${mute}`, !mute.length);
      }
    },
    async graphiques() {
      await signIn("ana"); const hours = Array.from({ length: 7 }, () => Array(24).fill(1));
      await page.route("**/api/stats?*", r => r.fulfill({ json: { who: "me", period: "month", years: [2026], people: [], public: false, linked: true, since: 1.8e9, listens: 3, minutes: 3,
        artists_n: 1, countries: { FR: { n: 2, artists: [["Nina", 2]] } }, activity: [["2026-01-01", 2], ["2026-01-02", 1]], unit: "day", hours,
        artists: [["Nina", 2]], tracks: [], albums: [], recent: [] } }));
      await tab("stats"); await see(".bars"); await page.focus(".bars"); await page.keyboard.press("ArrowRight"); await page.keyboard.press("ArrowRight");
      check("valeur écrite", /^2 .*1 écoute/.test(await text(".bars >> xpath=../div[1]")));
      await page.focus(".heat"); await page.keyboard.press("ArrowRight"); await page.keyboard.press("ArrowDown"); check("jour suivant", await page.evaluate(() => [...document.querySelectorAll(".heat [data-tip]")].findIndex(x => x.matches(".at")) === 24));
      await page.focus('.pill[data-cc="FR"]'); await page.keyboard.press("Enter");
      check("le pays garde la place", await page.evaluate(() => document.activeElement.matches('.pill.sel[data-cc="FR"]')));
    },
    async etroit() {
      const long = "Orchestre philharmonique départemental de Donaudampfschifffahrtsgesellschaft";
      for (const width of [320, 360]) {
        await page.setViewportSize({ width, height: 800 }); await page.click("[data-auth=signup]"); check("inscription à " + width, await fits());
        await page.click("[data-auth=login]"); for (const os of ["ios", "and", "pc"]) { await page.click(`[data-os=${os}]`); check(`accueil ${os} à ${width}`, await fits()); }
      }
      await signIn("ana"); const show = await fakeFeed();
      await page.route("**/api/recent", r => r.fulfill({ json: { items: [{ id: "1", title: long, artist: long, ago: "hier", mine: true, status: "ok", sid: "x" }] } }));
      await page.route("**/api/playlists", r => r.fulfill({ json: { sharing: true, mine: [{ pid: "1", name: long, count: 3 }], followed: [], others: [{ name: long, owner: "bob", count: 1 }],
        artists: [{ id: "a", name: long, got: 1, last: long, checked: "hier", cap: 25 }] } }));
      await show([bot("w1", { artist: { name: long, follow: "", alts: [long], albums: [], tracks: [{ title: long, album: long }] } })]);
      for (const width of [320, 360, 1000]) {
        await page.setViewportSize({ width, height: 800 });
        for (const name of ["feed", "recent"]) { await tab(name); await page.waitForTimeout(300); check(`noms longs, ${name} à ${width}`, await fits()); }
      }
    },
    async panne() {
      await signIn("ana"); await page.route("**/api/me", r => r.abort()); await page.reload(); await see("#offline");
      check("pas la page de connexion", !await visible("#login")); await page.unroute("**/api/me"); await see("#app"); check("message parti", !await visible("#offline"));
      errors.length = 0;                                        // les appels coupés exprès
    },
  };
};
