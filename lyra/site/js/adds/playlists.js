/* « Mes playlists » : suivies, automatiques, à soi, artistes suivis et découvertes */
import { api } from "../common/api.js";
import { capOptions } from "../common/caps.js";
import { copyFrom } from "../common/clipboard.js";
import { $, esc } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { plainName } from "../common/icons.js";
import { onReset } from "../common/session.js";
import { setBusy, startPoll } from "../feed/feed.js";

/* p : une playlist ; source : la playlist suivie d'où elle vient, s'il y en a une */
function playlistHtml(p, source, sharing) {
  const tags = [];
  if (source) tags.push(T`${esc(source.source)} · ${source.found}/${source.total} dans Lyrathek · relue ${esc(source.synced)}`);
  else if (p.auto) tags.push(T`automatique (chaque nuit)`);
  if (!source) tags.push(T`${p.count} titre(s)`);
  if (p.public) tags.push(T`publique`);
  return `<div class="pl"><div class="t">${esc(plainName(p.name))}</div><div class="a">${tags.join(" · ")}</div>
    <div class="acts">
      <button class="btn ghost small" data-plpub="${esc(p.pid)}" data-on="${p.public ? 0 : 1}">${p.public ? T`Rendre privée` : T`Rendre publique`}</button>
      ${sharing ? `<button class="btn ghost small" data-plshare="${esc(p.pid)}" data-name="${esc(p.name)}">${T`Partager`}</button>` : ""}
      ${source ? `<button class="btn ghost small" data-plsync="${esc(source.id)}" title="${T`Relire la playlist maintenant`}">${T`Actualiser`}</button>
               <button class="btn ghost small" data-plstop="${esc(source.id)}" data-name="${esc(p.name)}">${T`Arrêter`}</button>` : ""}
    </div></div>`;
}
function artistsHtml(list) {
  const rows = (list || []).map(a => `<div class="pl"><div class="t">${esc(a.name)}</div>
    <div class="a">${T`${a.got} titre(s) reçu(s)`}${a.last ? T` · dernier ${esc(a.last)}` : ""}${a.waiting ? T` · ${a.waiting} en attente du plafond` : ""}${T` · vérifié ${esc(a.checked)}`}</div>
    <div class="acts">
      <select data-artcap="${esc(a.id)}" aria-label="${T`Plafond`}">${capOptions(a.cap)}</select>
      <button class="btn ghost small" data-artcheck="${esc(a.id)}" title="${T`Chercher ses nouveautés maintenant`}">${T`Actualiser`}</button>
      <button class="btn ghost small" data-artstop="${esc(a.id)}" data-name="${esc(a.name)}">${T`Arrêter`}</button>
    </div></div>`).join("");
  return `<div><b class="sub">${T`Artistes suivis`}</b>
    ${rows || `<div class="hint mt4">${T`Aucun pour l'instant. Écris le nom d'un artiste dans la barre de recherche (ou colle le lien d'une chaîne YouTube) puis « Suivre » : ses nouveautés arriveront toutes seules.`}</div>`}</div>`;
}
function discoverHtml(d) {
  if (!d) return "";
  const btn = d.off ? `<button class="btn ghost small" data-disc="1">${T`Réactiver`}</button>`
            : d.done ? "" : `<button class="btn ghost small" data-disc="1">${T`Lancer maintenant`}</button>`;
  const st = d.off ? T`désactivées (playlist supprimée dans l'appli)`
           : d.done ? T`cette semaine : ${d.arrived}/${d.count} arrivées · prochaines lundi`
           : T`les premières arrivent la nuit prochaine (puis chaque lundi)`;
  return `<div class="pl"><div class="t">${T`Découvertes de la semaine`}</div>
    <div class="a">${T`${d.n} morceaux <b>hors de Lyrathek</b>, d'artistes proches de ceux que tu écoutes : ${st}.`}
      ${T`Écoute ou mets en favori ceux que tu veux garder : les autres partent à la corbeille au bout de ${d.keep_weeks} semaines.`}</div>
    ${btn ? `<div class="acts">${btn}</div>` : ""}</div>`;
}
export async function loadPlaylists() {
  const box = $("#mypl");
  try {
    const r = await api("/api/playlists");
    const sources = Object.fromEntries(r.followed.map(f => [f.id, f]));
    const rows = (r.mine || []).map(p => playlistHtml(p, sources[p.follow], r.sharing)).join("");
    box.innerHTML = `<b>${T`Mes playlists`}</b>
      <div class="hint mt6 mb4">${T`<b>Publique</b> : les autres comptes Lyrathek la voient dans leur appli (« Playlists partagées »).`}
        ${r.sharing ? T`<b>Partager</b> : un lien que n'importe qui peut écouter dans son navigateur, sans compte (valable 30 jours).` : ""}</div>
      ${r.relogin ? `<div class="hint">${T`Reconnecte-toi une fois pour gérer tes playlists ici.`}</div>` : ""}
      ${rows || `<div class="hint">${T`Pas encore de playlist.`}</div>`}
      ${discoverHtml(r.discover)}
      ${artistsHtml(r.artists)}
      <div class="hint mt10">${T`Colle un lien de playlist <b>Spotify, Deezer, YouTube, YouTube Music, Apple Music ou SoundCloud</b> dans la barre de recherche : je la recrée dans l'appli et je la garde à jour chaque nuit.`}</div>
      ${(r.others || []).length ? `<div><b class="sub">${T`Partagées par les autres`}</b>
        ${r.others.map(o => `<div class="hint mt4">${T`${esc(plainName(o.name))}, de ${esc(o.owner)} · ${o.count} titre(s)`}</div>`).join("")}
        <div class="hint mt4">${T`Elles sont déjà dans ton appli, rubrique playlists.`}</div></div>` : ""}`;
  } catch (err) { box.innerHTML = `<div class="err">${esc(err.message)}</div>`; }
}
onReset(() => { $("#mypl").innerHTML = ""; });

$("#mypl").addEventListener("change", async e => {
  const c = e.target.closest("[data-artcap]");
  if (!c) return;
  try { await api("/api/artists/cap", { body: { fid: c.dataset.artcap, cap: +c.value } }); }
  catch (err) { alert(err.message); loadPlaylists(); }
});
async function shareLink(btn) {
  btn.disabled = true;
  try {
    const r = await api("/api/playlists/share", { body: { pid: btn.dataset.plshare, days: 30 } });
    const text = T`Écoute ma playlist « ${btn.dataset.name} » sur Lyrathek`;
    if (navigator.share) await navigator.share({ title: btn.dataset.name, text, url: r.url }).catch(() => {});
    else copyFrom(btn, r.url);
  } catch (err) { alert(err.message); }
  btn.disabled = false;
}

/* Lance un travail de la file : le bouton le dit, le fil le suit */
async function launch(button, path, body) {
  button.disabled = true;
  try { await api(path, { body }); button.textContent = T`C'est parti`; setBusy(); startPoll(); }
  catch (err) { alert(err.message); button.disabled = false; }
}
/* Change un réglage puis relit la liste */
async function change(path, body) {
  try { await api(path, { body }); loadPlaylists(); return true; } catch (err) { alert(err.message); return false; }
}
$("#mypl").addEventListener("click", async e => {
  const b = e.target.closest("button");
  if (!b) return;
  const d = b.dataset;
  if (d.plshare) shareLink(b);
  else if (d.artcheck) launch(b, "/api/artists/check", { fid: d.artcheck });
  else if (d.plsync) launch(b, "/api/playlists/sync", { id: d.plsync });
  else if (d.disc) launch(b, "/api/playlists/discover", {});
  else if (d.plpub) {
    b.disabled = true;
    if (!await change("/api/playlists/public", { pid: d.plpub, on: d.on === "1" })) b.disabled = false;
  } else if (d.artstop) {
    if (confirm(T`Ne plus suivre ${d.name} ? Ses morceaux déjà reçus restent dans Lyrathek.`)) change("/api/artists/unfollow", { fid: d.artstop });
  } else if (d.plstop) {
    if (confirm(T`Ne plus suivre « ${d.name} » ? La playlist reste dans l'appli, mais ne sera plus mise à jour.`)) change("/api/playlists/unfollow", { id: d.plstop });
  }
});
