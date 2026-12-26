/* Envoyer des fichiers : un extrait à reconnaître, ou des morceaux déjà à soi */
import { api } from "../common/api.js";
import { $ } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { popup } from "../common/popup.js";
import { onReset } from "../common/session.js";
import { openTab } from "../common/tabs.js";
import { refresh, setBusy, setSending, showWork, startPoll } from "../feed/feed.js";

const closeTools = popup($("#toolsBtn"), $("#tools"));
onReset(closeTools);
let maxMb = 200, clipMb = 25;                    // un morceau, un extrait : le serveur dit ses limites
export function limitFiles(file, clip) { maxMb = file || maxMb; clipMb = clip || clipMb; }

/* Un extrait (vidéo ou audio du téléphone, ou micro) */
$("#fileBtn").addEventListener("click", () => $("#file").click());
$("#file").addEventListener("change", async () => {
  const f = $("#file").files[0]; $("#file").value = "";
  if (!f) return;
  if (f.size > clipMb * 1048576) { alert(T`Fichier trop gros (${clipMb} Mo max). Coupe un extrait plus court.`); return; }
  await upload(f, f.type || "application/octet-stream");
});
export async function upload(blob, type) {
  openTab("feed"); showWork(T`Envoi de l'extrait…`);
  try { await api("/api/listen", { body: blob, raw: true, type }); setBusy(); }
  catch (err) { alert(err.message); }
  refresh(true); startPoll();
}

/* Mes fichiers, rangés dans Lyrathek */
$("#ownBtn").addEventListener("click", () => $("#own").click());
$("#own").addEventListener("change", async () => {
  const files = [...$("#own").files], errors = []; $("#own").value = "";
  if (files.length) openTab("feed");
  for (const [i, f] of files.entries()) {
    setSending(T`Envoi de « ${f.name} » (${i + 1}/${files.length})…`);
    if (f.size > maxMb * 1048576) { errors.push(f.name + " : " + T`Fichier trop gros (${maxMb} Mo max).`); continue; }
    try { await api("/api/upload?name=" + encodeURIComponent(f.name), { body: f, raw: true }); }
    catch (err) { errors.push(f.name + " : " + err.message); }
  }
  setSending(""); setBusy();
  if (errors.length) alert(errors.join("\n"));
  refresh(true); startPoll();
});
