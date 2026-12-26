/* Les appels au serveur */
import { T } from "./i18n.js";
import { resetSession, session } from "./session.js";

/* api("/api/x") lit ; api("/api/x", { body }) écrit, en JSON, ou tel quel avec raw. */
export async function api(path, opts = {}) {
  const o = { method: opts.body !== undefined ? "POST" : "GET", headers: {}, credentials: "same-origin" };
  const from = session.user ? session.id : null;
  if (o.method === "POST") o.headers["X-Lyra"] = "1";
  if (opts.body !== undefined) {
    if (opts.raw) { o.body = opts.body; o.headers["Content-Type"] = opts.type || "application/octet-stream"; }
    else { o.body = JSON.stringify(opts.body); o.headers["Content-Type"] = "application/json"; }
  }
  const r = await fetch(path, o);
  let data = {};
  try { data = await r.json(); } catch (e) {}
  // La personne est partie entre-temps : sa réponse n'arrive jamais à la suivante
  if (from !== null && from !== session.id) return new Promise(() => {});
  if (r.status === 401 && from !== null) { resetSession(); throw new Error(T`connexion requise`); }
  if (!r.ok) throw new Error(data.error || (T`Erreur ${r.status}`));
  return data;
}
