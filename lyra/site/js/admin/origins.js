/* Admin : pays des artistes, pour la carte des statistiques */
import { api } from "../common/api.js";
import { countryName, loadWorld } from "../common/countries.js";
import { $, esc } from "../common/dom.js";
import { LOCALE, T } from "../common/i18n.js";
import { onReset } from "../common/session.js";

let artists = [];
onReset(() => { artists = []; });
export async function loadOrigins() {
  const box = $("#origins"); if (!box) return;
  let world;
  try {
    artists = (await api("/api/admin/origins")).artists;
    world = await loadWorld();
  } catch (err) { box.innerHTML = `<div class="err">${esc(err.message)}</div>`; return; }
  const lost = artists.filter(a => !a.country && !a.manual).slice(0, 12);
  const all = [...Object.keys(world.paths), ...Object.keys(world.dots)].map(c => [c, countryName(c)]).sort((a, b) => a[1].localeCompare(b[1], LOCALE));
  box.innerHTML = `<b>${T`Pays des artistes`}</b><div class="hint mt4">${T`Pour la carte des statistiques. Lyrathek les demande à MusicBrainz ; corrige ici ceux qui manquent ou qui sont faux.`}</div>
    ${lost.length ? `<div class="pills mt8">${lost.map(a => `<button class="pill" data-cc data-artist="${esc(a.name)}">${esc(a.name)}</button>`).join("")}</div>` : ""}
    <input class="mt8" id="orName" list="orList" placeholder="${T`Artiste`}" aria-label="${T`Artiste`}" autocomplete="off"><datalist id="orList">${artists.map(a => `<option value="${esc(a.name)}">`).join("")}</datalist>
    <select class="mt8 wide" id="orCountry" aria-label="${T`Pays`}"><option value="">${T`Demander à MusicBrainz`}</option>${all.map(([c, l]) => `<option value="${c}">${esc(l)}</option>`).join("")}</select>
    <div class="acts"><button class="btn small" id="orSave">${T`Enregistrer`}</button></div><div class="hint mt6" id="orRes" role="status"></div>`;
}
function showOrigin() {
  const a = artists.find(x => x.name === $("#orName").value.trim());
  if (a) $("#orCountry").value = a.country || "";
}
$("#admin").addEventListener("input", e => { if (e.target.id === "orName") showOrigin(); });
$("#admin").addEventListener("click", async e => {
  const p = e.target.closest("[data-artist]");
  if (p) { $("#orName").value = p.dataset.artist; showOrigin(); $("#orCountry").focus(); return; }
  if (e.target.id !== "orSave") return;
  const name = $("#orName").value.trim(), country = $("#orCountry").value;
  try {
    await api("/api/admin/origins", { body: { artist: name, country } });
    await loadOrigins(); $("#orRes").textContent = country ? T`${name} : ${countryName(country)}` : T`${name} sera redemandé à MusicBrainz.`;
  } catch (err) { $("#orRes").textContent = err.message; }
});
