/* Combien de titres par semaine pour un artiste suivi */
import { T } from "./i18n.js";

const CAPS = [[10, T`10 titres / semaine`], [25, T`25 titres / semaine`], [50, T`50 titres / semaine`], [0, T`sans limite`]];
export function capOptions(chosen) {
  return CAPS.map(([v, l]) => `<option value="${v}" ${v === chosen ? "selected" : ""}>${l}</option>`).join("");
}
