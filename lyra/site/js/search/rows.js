/* Une ligne de résultat : dans la liste sous la barre, et dans la page de recherche */
import { coverHtml } from "../common/covers.js";
import { esc } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { icon, PLAY } from "../common/icons.js";

/* Le texte cherché, en gras */
function hl(text, q) {
  const i = text.toLowerCase().indexOf(q.toLowerCase());
  if (i < 0) return esc(text);
  return esc(text.slice(0, i)) + "<mark>" + esc(text.slice(i, i + q.length)) + "</mark>" + esc(text.slice(i + q.length));
}
const line = (attrs, art, title, sub, go) => `<button ${attrs} class="row2">${art}<span class="tx"><b>${title}</b>${sub ? `<span>${sub}</span>` : ""}</span>${go}</button>`;
const label = (name, text, cls = "") => `<span class="go ${cls}">${name ? icon(name) : ""}${text}</span>`;

/* Déjà là. n : la place dans la liste des trouvailles */
export function foundRow(x, n, q, attrs = "") {
  const sub = x.kind === "song" ? [x.artist, x.album].filter(Boolean).join(" · ") : x.kind === "album" ? T`Album · ${x.artist}` : T`Artiste`;
  return line(`${attrs} data-found="${n}"`, coverHtml(x.cover, 96, { album: "disc", artist: "user" }[x.kind]).replace('class="art"', x.kind === "artist" ? 'class="art round"' : 'class="art"'), hl(x.title, q), esc(sub),
    x.kind === "song" ? `<span class="go">${PLAY}${T`Écouter`}</span>` : label("", T`Ouvrir`));
}
/* À demander. it.asked : c'est fait */
export function addRow(it, n, q, attrs = "") {
  const artist = it.type === "artist";
  const art = it.cover ? `<img class="art${artist ? " round" : ""}" src="${esc(it.cover)}" alt="" loading="lazy" referrerpolicy="no-referrer">`
                       : `<span class="art${artist ? " round" : ""}">${icon(artist ? "user" : "music")}</span>`;
  const sub = artist ? T`Artiste` : [it.video ? T`Vidéo` : T`Titre`, it.artist, it.duration].filter(Boolean).map(esc).join(" · ");
  const go = artist ? `<span data-full class="go${it.follow ? " done" : ""}" data-sfollow="${n}">${it.follow ? T`Suivi` : T`Suivre`}</span>`
    : it.asked ? label("check", T`Demandé`, "done") : label("plus", T`Ajouter`, "main");
  return line(`${attrs} data-add-n="${n}"`, art, hl(artist ? it.name : it.title, q), sub, go);
}
export const wordRow = (w, n, q, attrs = "") => line(`${attrs} data-word="${n}"`, `<span class="art bare">${icon("search")}</span>`, hl(w, q), "", "");
export const askRow = (q, attrs = "") => line(`${attrs} data-ask`, `<span class="art bare">${icon("up")}</span>`, T`Demander « ${esc(q)} » à Lyrathek`, T`Il cherche et télécharge le bon morceau`, "");
