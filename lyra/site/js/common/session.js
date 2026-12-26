/* La personne connectée. Chaque module qui garde quelque chose d'elle donne ici comment
   commencer (onStart) et comment tout oublier (onReset) : la suivante sur la même page
   ne doit rien voir de la précédente. */
export const session = { user: null, id: 0 };    // id : change à chaque départ, pour écarter les réponses en retard
const starts = [], resets = [];
export const onStart = f => starts.push(f);
export const onReset = f => resets.push(f);

export function startSession(user) {
  session.user = user;
  starts.forEach(f => f());
}
export function resetSession() {
  session.user = null; session.id++;
  for (const f of resets) try { f(); } catch (e) { console.error(e); }      // un oubli raté n'empêche pas les autres
}
