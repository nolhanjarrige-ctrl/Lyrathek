/* Le HTML des statistiques. « chosen » vient de stats.js : la réponse du serveur et les choix faits. */
import { countryName } from "../common/countries.js";
import { coverHtml } from "../common/covers.js";
import { esc } from "../common/dom.js";
import { ago, num } from "../common/format.js";
import { LOCALE, T } from "../common/i18n.js";
import { PLAY } from "../common/icons.js";

const shade = (n, max) => !n ? 0 : Math.min(4, Math.max(1, Math.ceil(4 * Math.sqrt(n / max))));     // 4 teintes : la racine laisse voir les petits nombres
const plays = n => n === 1 ? T`1 écoute` : T`${num(n)} écoutes`;
const spent = m => m >= 120 ? T`${num(Math.round(m / 60))} h` : T`${m} min`;
const dayName = (d, o) => new Date(d + "T12:00").toLocaleDateString(LOCALE, o);
const slot = (x, unit) => unit === "day" ? dayName(x, { day: "numeric", month: "short" }) : unit === "year" ? x : dayName(x + "-01", { month: "short", year: "numeric" });
const scaleHtml = max => `<div class="scale">${T`moins`}${[0, 1, 2, 3, 4].map(k => `<i class="s${k}"></i>`).join("")}${T`plus`} · ${T`${num(max)} au plus`}</div>`;

function rankHtml(title, rows, line) {
  if (!rows.length) return "";
  return `<div class="card w2"><h3>${title}</h3>${rows.map((x, i) => line(x, i, `<span class="b" style="width:${Math.max(3, Math.round(x.n / rows[0].n * 100))}%"></span>`)).join("")}</div>`;
}
export function mapHtml({ data: r, country, world }) {
  const known = Object.entries(r.countries).filter(([c]) => c !== "?").sort((a, b) => b[1].n - a[1].n);
  const max = known.length ? known[0][1].n : 1, unknown = (r.countries["?"] || { n: 0 }).n;
  const look = c => `data-cc="${c}" class="s${shade((r.countries[c] || { n: 0 }).n, max)}${country === c ? " sel" : ""}"`;
  const pick = r.countries[country];
  const pill = ([c, x]) => `<button class="pill${country === c ? " sel" : ""}" aria-pressed="${country === c}" data-cc="${c}">${esc(countryName(c))} ${num(x.n)}</button>`;
  return `<div class="card w4" id="stMap"><h3>${T`D'où viennent les artistes`}</h3>
    <div class="read" role="status" data-rest>${!country ? T`Touche un pays pour voir ses artistes.` : pick
      ? `<b>${esc(countryName(country))}</b> · ${plays(pick.n)} : ${pick.artists.map(([a, k]) => `${esc(a)} (${num(k)})`).join(", ")}` : T`${esc(countryName(country))} : aucun artiste sur cette période.`}</div>
    <svg class="world" viewBox="${esc(world.viewBox || "0 0 1000 440")}" role="img" aria-label="${T`Carte du monde des écoutes`}">
      <path d="${esc(world.other || "")}" class="s0"/>${Object.entries(world.paths).map(([c, d]) => `<path d="${d}" ${look(c)}/>`).join("")}
      ${Object.entries(world.dots).filter(([c]) => r.countries[c]).map(([c, [x, y]]) => `<circle cx="${x}" cy="${y}" r="5" ${look(c)}/>`).join("")}</svg>
    ${known.length ? scaleHtml(max) + `<div class="pills mt10">${known.slice(0, 8).map(pill).join("")}</div>
      ${known.length > 8 ? `<details class="mt8" ${known.slice(8).some(([c]) => c === country) ? "open" : ""}><summary class="hint">${T`Tous les pays (${known.length})`}</summary><div class="pills">${known.slice(8).map(pill).join("")}</div></details>` : ""}` : ""}
    ${unknown ? `<div class="hint mt8">${T`Pays inconnu : ${plays(unknown)}.`}${r.pending ? " " + T`Encore ${num(r.pending)} artiste(s) à chercher, la carte se remplit petit à petit.` : ""}</div>` : ""}</div>`;
}
function timeHtml(r) {
  const max = Math.max(1, ...r.activity.map(a => a[1])), a = r.activity;
  return `<div class="card"><h3>${T`Écoutes au fil du temps`}</h3><div class="read" role="status" data-rest>${T`${num(max)} au plus`}</div>
    <div class="bars" tabindex="0" role="group" aria-label="${T`Écoutes au fil du temps`}">${a.map(([d, n]) => `<span data-tip="${esc(slot(d, r.unit))} · ${plays(n)}">${n ? `<i style="height:${Math.max(2, n / max * 100)}%"></i>` : ""}</span>`).join("")}</div>
    <div class="barlab"><span>${esc(slot(a[0][0], r.unit))}</span><span>${esc(slot(a[a.length - 1][0], r.unit))}</span></div></div>`;
}
function hoursHtml(r) {
  const max = Math.max(1, ...r.hours.flat()), day = i => dayName("2024-01-0" + (i + 1), { weekday: "short" }), long = i => dayName("2024-01-0" + (i + 1), { weekday: "long" });
  return `<div class="card"><h3>${T`Heures d'écoute`}</h3><div class="read" role="status" data-rest>${T`${num(max)} au plus`}</div>
    <div class="heat" tabindex="0" role="group" aria-label="${T`Heures d'écoute`}">${r.hours.map((l, i) => `<span class="d">${esc(day(i))}</span>${l.map((n, h) => `<i class="s${shade(n, max)}" data-tip="${esc(long(i))}, ${T`${h} h`} · ${plays(n)}"></i>`).join("")}`).join("")}
      <span></span>${[0, 6, 12, 18].map(h => `<span class="h">${T`${h} h`}</span>`).join("")}</div>${scaleHtml(max)}</div>`;
}
function yearHtml(r, who) {
  const [a, t, b, g] = [r.artists[0], r.tracks[0], r.albums[0], r.best], li = (k, v) => `<li><span class="hint">${k}</span><br><b>${v}</b></li>`;
  return `<div class="card year"><h2>${who === "me" ? T`Ton année ${r.period}` : T`L'année ${r.period}`}</h2>
    <ul>${a ? li(T`Artiste de l'année`, `${esc(a[0])} · ${plays(a[1])}`) : ""}${t ? li(T`Morceau de l'année`, `${esc(t.title)}, ${esc(t.artist)} · ${plays(t.n)}`) : ""}
      ${b ? li(T`Album de l'année`, `${esc(b.name)}, ${esc(b.artist)}`) : ""}${g ? li(T`Plus grosse journée`, `${dayName(g.day, { day: "numeric", month: "long" })} · ${plays(g.n)}`)
        + (g.streak > 1 ? li(T`Plus longue série`, T`${g.streak} jours de suite`) : "") + (g.new ? li(T`Artistes découverts`, num(g.new)) : "") : ""}</ul>
    ${r.tracks.length ? `<div class="acts2"><button class="btn small" id="stPlay">${PLAY}${T`Écouter les morceaux de l'année`}</button></div>` : ""}</div>`;
}
const isYear = period => /^\d/.test(period);
/* [les périodes, les personnes] */
export function filtersHtml({ data: r, period, who }) {
  const year = isYear(r.period);
  const periods = [["week", T`7 jours`], ["month", T`30 jours`], ["year", T`1 an`], ["all", T`Toujours`]];
  const years = r.years.slice(0, 5); if (year && !years.includes(+r.period)) years.unshift(+r.period);
  return [
    [...periods, ...years.map(y => [String(y), y])].map(([k, l]) => `<button class="${k === period ? "on" : ""}" aria-pressed="${k === period}" data-period="${k}">${l}</button>`).join(""),
    r.people.length || r.public ? [["me", T`Moi`], ["all", T`Tout Lyrathek`], ...r.people.map(p => [p, p])].map(([k, l]) => `<button class="${k === who ? "on" : ""}" aria-pressed="${k === who}" data-who="${esc(k)}">${esc(l)}</button>`).join("") : "",
  ];
}
export function statsHtml(chosen) {
  const r = chosen.data, mine = r.who === "me";
  const priv = mine ? `<div class="card"><h3>${T`Qui voit mes statistiques ?`}</h3><label class="switch"><input type="checkbox" id="stPublic" ${r.public ? "checked" : ""}>
    <span>${T`Les montrer aux autres comptes de Lyrathek. Tes dernières écoutes, elles, restent toujours privées.`}</span></label></div>` : "";
  const note = !r.linked && mine ? T`Déconnecte-toi puis reconnecte-toi une fois : Lyrathek pourra alors relever tes écoutes.`
    : r.since ? T`Écoutes relevées toutes les 10 minutes depuis le ${new Date(r.since * 1000).toLocaleDateString(LOCALE, { day: "numeric", month: "long", year: "numeric" })}, sur ce site et dans ton application. Avant cette date, seule la dernière écoute de chaque morceau est connue ; les autres ne comptent que dans « Toujours ».` : T`Le premier relevé arrive dans quelques minutes.`;
  if (!r.listens) return `<div class="card"><b>${T`Pas encore d'écoute sur cette période.`}</b><p class="hint mb0">${note}</p></div>` + priv;
  const lands = Object.keys(r.countries).filter(c => c !== "?").length;
  return (isYear(r.period) ? yearHtml(r, chosen.who) : "")
    + `<div class="kpis">${[[num(r.listens), T`écoutes`], [spent(r.minutes), T`de musique`], [num(r.artists_n), T`artistes`], [num(lands), T`pays`]].map(([b, s]) => `<div class="kpi"><b>${b}</b><span>${s}</span></div>`).join("")}</div>`
    + mapHtml(chosen) + `<div class="side">${timeHtml(r)}${r.hours.flat().some(n => n) ? hoursHtml(r) : ""}</div>`
    + rankHtml(T`Artistes`, r.artists.map(([name, n]) => ({ name, n })), (x, i, b) => `<button class="rank" data-find="${esc(x.name)}"><span class="i">${i + 1}</span><span class="tx"><b>${esc(x.name)}</b>${b}</span><span class="k">${num(x.n)}</span></button>`)
    + rankHtml(T`Morceaux`, r.tracks.slice(0, 10), (x, i, b) => `<button class="rank" data-play1="${esc(x.id)}"><span class="i">${i + 1}</span>${coverHtml(x.id, 96)}<span class="tx"><b>${esc(x.title)}</b><span>${esc(x.artist)}</span>${b}</span><span class="k">${num(x.n)}</span></button>`)
    + rankHtml(T`Albums`, r.albums, (x, i, b) => `<button class="rank" data-find="${esc(x.name)}"><span class="i">${i + 1}</span>${coverHtml(x.id, 96, "disc")}<span class="tx"><b>${esc(x.name)}</b><span>${esc(x.artist)}</span>${b}</span><span class="k">${num(x.n)}</span></button>`)
    + ((r.alike || []).length ? `<div class="card w3 near"><h3>${T`Goûts proches`}</h3>${r.alike.map(x => `<button class="rank" data-who="${esc(x.user)}"><span class="tx"><b>${esc(x.user)}</b><span>${T`En commun : ${esc(x.artists.join(", "))}`}</span></span><span class="k">${x.percent} %</span></button>`).join("")}</div>` : "")
    + (r.recent.length ? `<div class="card w3 last"><h3>${T`Dernières écoutes`}</h3>${r.recent.slice(0, 8).map(x => `<button class="rank" data-play1="${esc(x.id)}">${coverHtml(x.id, 96)}<span class="tx"><b>${esc(x.title)}</b><span>${esc(x.artist)}</span></span><span class="k">${ago(x.ts)}</span></button>`).join("")}</div>` : "")
    + priv + (mine ? `<div class="hint">${note}</div>` : "");
}
