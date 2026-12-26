/* Recevoir un lien : bouton « Coller » et menu Partager du téléphone */
import { $ } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { onStart } from "../common/session.js";
import { fillText, focusSearch, offerText } from "./bar.js";

/* iPhone : pas d'entrée « Lyrathek » dans le menu Partager, on copie puis on colle ici */
if (navigator.clipboard && navigator.clipboard.readText) $("#pasteBtn").classList.remove("hidden");
$("#pasteBtn").addEventListener("click", async () => {
  let t = "";
  try { t = (await navigator.clipboard.readText() || "").trim(); }
  catch (e) { focusSearch(); alert(T`Je n'ai pas pu lire le presse-papiers : colle le lien dans la barre de recherche.`); return; }
  if (!t) { alert(T`Rien à coller : copie d'abord un lien (Partager → Copier le lien).`); return; }
  fillText(t);
});

/* Android, site installé : /partage renvoie sur /?partage=…, gardé le temps de se connecter */
const shared = new URLSearchParams(location.search).get("partage");
if (shared) try { sessionStorage.setItem("lyraShare", shared); } catch (e) {}
/* Rien ne part tout seul : n'importe quel site peut ouvrir cette adresse */
function offerShared() {
  let t = null;
  try { t = sessionStorage.getItem("lyraShare"); sessionStorage.removeItem("lyraShare"); } catch (e) {}
  if (t) offerText(t);
}
onStart(() => setTimeout(offerShared, 300));
