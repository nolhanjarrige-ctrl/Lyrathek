/* L'essentiel de la bibliothèque (playlists, albums récents, artistes), lu une fois pour
   l'accueil et le panneau de gauche, puis gardé une demi-minute. */
import { api } from "../common/api.js";
import { onReset } from "../common/session.js";

let kept = null, at = 0;
export function essentials(fresh) {
  if (fresh || !kept || Date.now() - at > 30000) {
    at = Date.now();
    const mine = kept = api("/api/music/home");
    mine.catch(() => { if (kept === mine) kept = null; });
  }
  return kept;
}
onReset(() => { kept = null; });
