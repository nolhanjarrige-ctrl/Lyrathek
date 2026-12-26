/* Heures, durées et nombres dans la langue de la page */
import { LOCALE, T } from "./i18n.js";

export function hhmm(ts) {
  const d = new Date(ts * 1000);
  return d.toLocaleTimeString(LOCALE, { hour: "2-digit", minute: "2-digit" });
}
export const mmss = s => { s = Math.max(0, Math.floor(s || 0)); const m = Math.floor(s / 60);
  return (m >= 60 ? Math.floor(m / 60) + ":" + String(m % 60).padStart(2, "0") : m) + ":" + String(s % 60).padStart(2, "0"); };
/* « 1 titre », « 12 titres » */
export const titles = n => n === 1 ? T`1 titre` : T`${num(n)} titres`;
export const albums = n => n === 1 ? T`1 album` : T`${num(n)} albums`;
export const num = n => n.toLocaleString(LOCALE);
export function ago(ts) {
  if (!ts) return T`jamais`;
  const m = Math.floor((Date.now() / 1000 - ts) / 60);
  if (m < 1) return T`à l'instant`; if (m < 60) return T`il y a ${m} min`;
  const h = Math.floor(m / 60); if (h < 24) return T`il y a ${h} h`;
  return T`il y a ${Math.floor(h / 24)} j`;
}
/* « 24 déc., 14:30 » */
export const dateTime = ts => new Date(ts * 1000).toLocaleString(LOCALE, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
