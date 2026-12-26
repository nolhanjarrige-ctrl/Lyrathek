/* « Admin » : une carte par fichier. Pour en ajouter une : écrire son HTML dans un nouveau
   fichier, avec son écoute des clics de #admin, puis la placer dans loadAdmin. */
import { api } from "../common/api.js";
import { $, esc } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { onReset } from "../common/session.js";
import { onTab } from "../common/tabs.js";
import { accountsHtml } from "./accounts.js";
import { backupsHtml } from "./backups.js";
import { downloadsHtml } from "./downloads.js";
import { fetesHtml } from "./fetes.js";
import { loadInvites } from "./invites.js";
import { loadOrigins } from "./origins.js";
import { styleHtml } from "./style.js";
import { loadTags } from "./tags.js";
import { startUpdates } from "./updates.js";

const group = (title, inside, cls = "") => `<section class="group"><h2>${title}</h2><div class="cards ${cls}">${inside}</div></section>`;
const queueHtml = r => `<div class="card"><b>${T`File d'attente`}</b><div class="hint">${r.running ? T`en cours pour ${esc(r.running)}` : T`libre`}${r.queue ? T` · ${r.queue} en attente` : ""}</div></div>`;

async function loadAdmin() {
  const box = $("#admin");
  box.innerHTML = `<div class="hint">${T`Chargement…`}</div>`;
  try {
    const r = await api("/api/admin");
    box.innerHTML = group(T`Comptes`, accountsHtml(r.users) + `<div class="card" id="invites"><div class="hint">${T`Chargement…`}</div></div>`)
      + group(T`Serveur`, startUpdates(r.updates) + downloadsHtml(r.downloads) + styleHtml(r.style) + backupsHtml(r.backups) + queueHtml(r), "server")
      + group(T`Bibliothèque`, `<div class="card" id="tagsBox"></div>` + fetesHtml(r.fetes) + `<div class="card" id="origins"></div>`);
    loadInvites(); loadOrigins(); loadTags();
  } catch (err) { box.innerHTML = `<div class="err">${esc(err.message)}</div>`; }
}
onTab("admin", loadAdmin);
onReset(() => { $("#admin").innerHTML = ""; });
$("#admin").addEventListener("reload", loadAdmin);              // une carte a tout changé
