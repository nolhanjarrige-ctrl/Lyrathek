/* Un artiste trouvé : ses morceaux à cocher, ses albums, et le suivre */
import { esc } from "../common/dom.js";
import { capOptions } from "../common/caps.js";
import { hhmm } from "../common/format.js";
import { T } from "../common/i18n.js";
import { icon, PLAY } from "../common/icons.js";

/* Les choix faits dans le fil, par message */
export const pickedTracks = new Map();          // id -> Set(numéros cochés)
export const expanded = new Set();              // ids dont la liste est dépliée
export const albumsShown = new Set();           // ids où l'on regarde les albums, pas les morceaux

export function artistHtml(it) {
  const a = it.artist, chosen = pickedTracks.get(it.id) || new Set();
  const tab = a.albums.length && albumsShown.has(it.id) ? "albums" : "tracks";
  const seg = a.albums.length ? `<div class="seg">
      <button data-view="tracks" data-id="${it.id}" class="${tab === "tracks" ? "on" : ""}" aria-pressed="${tab === "tracks"}">${T`Morceaux (${a.tracks.length})`}</button>
      <button data-view="albums" data-id="${it.id}" class="${tab === "albums" ? "on" : ""}" aria-pressed="${tab === "albums"}">${T`Albums (${a.albums.length})`}</button></div>` : "";
  const head = `<div class="ahead">${a.cover ? `<img src="${esc(a.cover)}" alt="" referrerpolicy="no-referrer" class="${a.album ? "square" : ""}">` : ""}
      <div><b>${esc(a.name)}</b><br><span class="hint">${a.sub ? esc(a.sub) + " · " : ""}${T`${a.tracks.length} titres · ${a.tracks.filter(t => t.owned).length} déjà dans Lyrathek`}${a.tracks.some(t => t.asked) ? T` · ${a.tracks.filter(t => t.asked).length} demandé(s)` : ""}</span></div></div>
      ${(a.alts || []).length && !it.used ? `<div class="abar mt6 mb4"><span class="hint">${T`Pas lui ?`}</span>
        ${a.alts.map((n, k) => `<button class="btn ghost small" data-artalt="${k}" data-id="${it.id}">${esc(n)}</button>`).join("")}</div>` : ""}`;
  if (tab === "albums") {
    const rows = a.albums.map((al, k) => `<button class="alb" data-album="${k}" data-id="${it.id}">
        ${al.cover ? `<img src="${esc(al.cover)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : `<span class="noimg">${icon("disc")}</span>`}
        <span><span class="t">${esc(al.title)}</span><br><span class="a">${esc(al.type || "Album")}${al.year ? " · " + esc(al.year) : ""}</span></span>
        <span class="go">${icon("right")}</span></button>`).join("");
    return `<div class="msg bot wide">${head}${seg}<div class="tracks">${rows}</div><span class="when">${hhmm(it.ts)}</span></div>`;
  }
  const open = expanded.has(it.id), LIM = 15;
  const free = a.tracks.map((t, k) => k).filter(k => !a.tracks[k].owned && !a.tracks[k].asked);
  const rows = a.tracks.map((t, k) => {
    if (!open && k >= LIM) return "";
    const img = t.cover ? `<img src="${esc(t.cover)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : `<span class="noimg">${icon("music")}</span>`;
    const key = it.id + "|ar:" + k;
    const off = t.owned || t.asked;
    return `<div class="cand trk${off ? " owned" : ""}" data-key="${esc(key)}">
      <button class="play" data-play="ar:${k}" data-id="${it.id}" aria-label="${T`Écouter un extrait`}">${PLAY}</button>
      <label class="pick"><input type="checkbox" data-sel="${k}" data-id="${it.id}" ${off ? "disabled" : ""} ${chosen.has(k) && !off ? "checked" : ""}>
        ${img}<span><span class="t">${esc(t.title)}</span><br><span class="a">${esc(t.album && t.album !== t.title ? t.album : (a.channel ? T`Vidéo` : T`Single`))}${t.duration ? " · " + esc(t.duration) : ""}</span></span>
        ${t.owned ? `<span class="own">${T`déjà là`}</span>` : t.asked ? `<span class="own asked">${T`demandé`}</span>` : ""}</label><span class="prog"></span></div>`;
  }).join("");
  const more = !open && a.tracks.length > LIM
    ? `<button class="btn ghost small more" data-more="${it.id}">${T`Afficher les ${a.tracks.length - LIM} autres`}</button>` : "";
  return `<div class="msg bot wide">${head}${seg}
    <div class="hint mb8">${T`Coche ceux que tu veux, ou prends tout.`}</div>
    <div class="tracks">${rows}</div>${more}
    <div class="abar">
      <button class="btn small" data-artist="sel" data-id="${it.id}" ${chosen.size ? "" : "disabled"}>${T`Prendre la sélection (${chosen.size})`}</button>
      <button class="btn ghost small" data-artist="all" data-id="${it.id}" ${free.length ? "" : "disabled"}>${T`Tout prendre (${free.length})`}</button>
      ${a.can_title ? `<button class="btn ghost small" data-artist="title" data-id="${it.id}">${T`Je cherchais un titre`}</button>` : ""}
    </div>${followHtml(it)}<span class="when">${hhmm(it.ts)}</span></div>`;
}

function followHtml(it) {
  const a = it.artist;
  if (a.follow === null || a.follow === undefined) return "";
  if (a.follow) return `<div class="hint mt8">${T`Tu suis ${esc(a.name)} : ses nouveautés arrivent toutes seules (réglages dans Mes ajouts → Mes playlists).`}</div>`;
  return `<div class="abar mt8" data-full>
      <button class="btn ghost small" data-follow="${it.id}">${T`Suivre ${esc(a.name)}`}</button>
      <select data-capfor="${it.id}" aria-label="${T`Plafond`}">${capOptions(25)}</select></div>
    <div class="hint" data-full>${a.channel ? T`Ses prochaines vidéos seront téléchargées automatiquement.` : T`Ses prochains albums et singles seront téléchargés automatiquement.`}</div>`;
}
