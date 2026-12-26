/* Les textes : le français est écrit ici et sert de clé, la page apporte les traductions
   de la langue en cours (voir i18n.py et la balise #texts des pages). */
export const LANG = document.documentElement.lang;
export const LOCALE = LANG === "fr" ? "fr-FR" : "en-GB";
const TEXTS = JSON.parse(document.querySelector("#texts").textContent);

/* En français, une ponctuation haute ou un guillemet ne part pas seul à la ligne (de même dans i18n.py) */
export const typeset = LANG === "fr" ? s => s.replace(/ (?=[:;?!»])/g, "\u00a0").replace(/« /g, "«\u00a0") : s => s;

/* T suivi d'un gabarit : le texte dans la langue de la page. Un ${…} devient {0}, {1}… dans la clé. */
export function T(parts, ...vals) {
  const key = parts.reduce((a, p, i) => a + "{" + (i - 1) + "}" + p);
  return typeset(TEXTS[key] || key).replace(/\{(\d+)\}/g, (_, i) => vals[i]);
}

/* Choix gardé par le navigateur pour les pages d'avant la connexion */
export function rememberLang(lang) {
  document.cookie = "lyra_lang=" + lang + "; Path=/; Max-Age=31536000; SameSite=Lax";
}
