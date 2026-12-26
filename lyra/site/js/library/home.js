/* L'accueil : raccourcis, playlists faites pour la personne, derniers ajouts, artistes */
import { $, esc } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { icon, isAuto, plainName } from "../common/icons.js";
import { onReset, session } from "../common/session.js";
import { onTab, setTitle } from "../common/tabs.js";
import { albumCard, artistCard, markCards, playlistCard, quickHtml } from "./cards.js";
import { essentials } from "./data.js";

const row = (title, cards, all) => cards.length ? `<section class="row1"><header><h2>${title}</h2>${all
  ? `<button class="link" data-go="${all}">${T`Tout afficher`}</button>` : ""}</header><div class="cards1">${cards.join("")}</div></section>` : "";

/* Huit raccourcis pris tour à tour dans ce que la personne écoute */
function quick(r) {
  const albums = r.recent.map(a => ["album", a.id, a.name, a.cover]), lists = [...r.playlists].sort((a, b) => isAuto(b.name) - isAuto(a.name))
    .map(p => ["playlist", p.id, plainName(p.name), p.cover]), artists = r.artists.map(a => ["artist", a.id, a.name, a.cover]);
  const out = [];
  for (let k = 0; out.length < 8 && k < 8; k++) for (const [from, n] of [[lists, 2], [albums, 1], [artists, 1]])
    for (const x of from.slice(k * n, k * n + n)) if (out.length < 8) out.push(x);
  return out.length > 3 ? `<div class="quick">${out.map(x => quickHtml(...x)).join("")}</div>` : "";
}
const emptyHtml = () => `<div class="empty"><h2>${T`Ta bibliothèque est vide : demande ta première musique !`}</h2>
  <p>${icon("pencil")}<span>${T`Écris le titre et l'artiste, par exemple « Angèle Balance ton quoi ».`}</span></p>
  <p>${icon("link")}<span>${T`Colle un lien YouTube, TikTok, Instagram, Spotify…`}</span></p>
  <p>${icon("mic")}<span>${T`Fais écouter une musique qui passe.`}</span></p>
  <button class="btn" data-ask-focus>${T`Demander une musique`}</button></div>`;

function hello() {
  const name = session.user[0].toUpperCase() + session.user.slice(1), h = new Date().getHours();
  setTitle(h >= 5 && h < 18 ? T`Bonjour ${name}` : T`Bonsoir ${name}`);
}
onTab("home", async () => {
  hello();
  const id = session.id, box = $("#homePane");
  if (!box.innerHTML) box.innerHTML = `<div class="hint">${T`Chargement…`}</div>`;
  let html;
  try {
    const r = await essentials(), mine = r.playlists.filter(p => !isAuto(p.name));
    html = quick(r) + row(T`Fait pour toi`, r.playlists.filter(p => isAuto(p.name)).map(playlistCard), "playlists")
      + row(T`Derniers ajouts`, r.newest.map(albumCard), "newest") + row(T`Tes artistes`, r.artists.map(artistCard), "artists")
      + row(T`Réécouter`, r.recent.map(albumCard)) + row(T`Playlists`, mine.map(playlistCard), "playlists");
    if (!r.newest.length && !r.playlists.length) html = emptyHtml();
  } catch (err) { html = `<div class="err">${esc(err.message)}</div>`; }
  if (id === session.id) { box.innerHTML = html; markCards(); }
});
onReset(() => { $("#homePane").innerHTML = ""; });
