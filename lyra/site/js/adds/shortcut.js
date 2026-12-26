/* Le raccourci iPhone « Envoyer à Lyrathek » et sa clé personnelle */
import { api } from "../common/api.js";
import { copyFrom } from "../common/clipboard.js";
import { $ } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { onReset } from "../common/session.js";

$("#shareUrl").textContent = location.origin + "/api/share";
function showKey(key) {
  $("#keyVal").value = key;
  $("#keyBox").classList.toggle("hidden", !key); $("#keyBtn").classList.toggle("hidden", !!key);
}
onReset(() => showKey(""));
$("#keyBtn").addEventListener("click", async () => {
  try {
    let r = await api("/api/key");
    if (!r.key) r = await api("/api/key", { body: {} });
    showKey(r.key);
  } catch (err) { alert(err.message); }
});
$("#keyCopy").addEventListener("click", () => copyFrom($("#keyCopy"), $("#keyVal").value));
$("#keyNew").addEventListener("click", async () => {
  if (!confirm(T`Créer une nouvelle clé ? Le raccourci actuel devra être mis à jour.`)) return;
  try { showKey((await api("/api/key", { body: {} })).key); } catch (err) { alert(err.message); }
});
