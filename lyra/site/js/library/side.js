/* « Ma bibliothèque » : à gauche sur grand écran, une page à part sur téléphone */
import { api } from "../common/api.js";
import { $, each, esc, press } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { onReset, onStart, session } from "../common/session.js";
import { onTab } from "../common/tabs.js";
import { playList } from "../player/player.js";
import { albumLine, artistLine, lineHtml, markCards, playlistLine } from "./cards.js";
import { essentials } from "./data.js";

const MANY = 200;                                // au-delà, la page « Tout afficher » prend le relais
let chip = "", asked = 0;

/* Sans choix : les favoris, puis deux playlists, un album, un artiste, et ainsi de suite */
function mixed(r) {
  const out = [lineHtml("starred", null, T`Favoris`, T`Tes morceaux préférés`)];
  const lists = r.playlists.map(playlistLine), albums = r.recent.map(albumLine), artists = r.artists.map(artistLine);
  while (lists.length + albums.length + artists.length) out.push(...lists.splice(0, 2), ...albums.splice(0, 1), ...artists.splice(0, 1));
  return out;
}
const LINES = {
  "": async () => mixed(await essentials()),
  playlists: async () => (await essentials()).playlists.map(playlistLine),
  artists: async () => (await api("/api/music/artists")).artists.map(artistLine),
  albums: async () => { const r = await api("/api/music/albums"); return [...r.albums.map(albumLine), ...(r.next ? [""] : [])]; },
};
async function draw() {
  const n = ++asked, id = session.id, name = chip;
  let html;
  try {
    const lines = await LINES[name](), more = lines.length > MANY || lines.includes("");
    html = (lines.slice(0, MANY).join("") || `<div class="hint">${T`Rien pour l'instant.`}</div>`)
      + (more ? `<button class="btn ghost small wide mt8" data-go="${name}">${T`Tout afficher`}</button>` : "");
  } catch (err) { html = `<div class="err">${esc(err.message)}</div>`; }
  if (n !== asked || id !== session.id) return;
  $("#sideList").innerHTML = html; markCards();
}
/* Après une arrivée ou un changement de playlist */
export async function refreshLibrary() { await essentials(true).catch(() => {}); draw(); }

function pick(name) { chip = name; each("[data-chip]", b => press(b, b.dataset.chip === chip)); }
each("[data-chip]", b => b.addEventListener("click", () => { pick(chip === b.dataset.chip ? "" : b.dataset.chip); draw(); }));
$("#libMix").addEventListener("click", async () => {
  try { playList((await api("/api/music/random")).songs, 0); } catch (err) { alert(err.message); }
});
onTab("lib", draw);
onStart(draw);
onReset(() => { asked++; pick(""); $("#sideList").innerHTML = ""; });
pick("");
