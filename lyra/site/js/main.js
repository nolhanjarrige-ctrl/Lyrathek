/* Démarrage du site. Chaque écran a son dossier et branche lui-même ses boutons ; il
   suffit de l'importer. L'ordre compte peu : les écrans se parlent par common/session.js
   (arrivée et départ d'une personne) et common/tabs.js (ouverture d'une page). */
import { loadMe } from "./account.js";
import "./adds/playlists.js";
import "./adds/recent.js";
import "./adds/shortcut.js";
import "./admin/admin.js";
import { $ } from "./common/dom.js";
import { startSession } from "./common/session.js";
import "./feed/answers.js";
import "./feed/feed.js";
import "./home/guide.js";
import { showLogin } from "./home/login.js";
import "./library/home.js";
import "./library/library.js";
import "./library/side.js";
import "./player/panel.js";
import "./search/bar.js";
import "./search/recording.js";
import "./search/sharing.js";
import "./search/uploads.js";
import "./stats/stats.js";

/* Sans réponse, la personne est peut-être connectée : attendre, plutôt que lui montrer la connexion */
let me;
while (!(me = await loadMe())) {
  $("#offline").classList.remove("hidden");
  await new Promise(ok => setTimeout(ok, 3000));
}
$("#offline").classList.add("hidden");
if (me.user) startSession(me.user);
else {
  const code = new URLSearchParams(location.search).get("code");        // lien d'invitation
  if (code) $("#sc").value = code.toUpperCase();
  showLogin(code ? "signup" : "login", !!me.signup);
}
