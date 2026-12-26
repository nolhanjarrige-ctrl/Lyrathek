/* Une seule famille d'icônes : les dessins sont dans icons.svg, mis dans la page par le serveur */
export const icon = (name, cls = "") => `<svg class="i ${cls}" aria-hidden="true"><use href="#i-${name}"/></svg>`;
export const PLAY = icon("play", "f"), PAUSE = icon("pause", "f");

/* Les messages gardés par le serveur portent des émojis : ici ils deviennent des icônes sobres, ou rien */
const MARKS = { "✅": "check ok", "❌": "x bad", "⚠️": "alert warn", "🤔": "help warn", "🤷": "help warn", "❓": "help warn", "⬇️": "down", "📚": "library", "🗑": "x", "🔗": "link",
  "🕒": "clock", "⏳": "clock", "⏱️": "clock", "☕": "clock", "🎤": "mic", "🎙️": "mic", "🎧": "music", "🎵": "music", "🎯": "check ok", "📀": "disc", "📻": "list", "📁": "folder", "📱": "link", "🔔": "bell", "🔎": "search", "✏️": "pencil", "❤️": "heart", "⭐": "heart",
  "🌍": "", "✨": "", "🆕": "", "📺": "", "🧹": "", "👋": "", "👌": "", "🔁": "", "🕰️": "", "🎲": "", "🔑": "", "🔒": "",
  "🎄": "", "🥂": "", "💘": "", "🐣": "", "🎶": "", "☀️": "", "🎃": "" };
export const markRe = new RegExp("(" + Object.keys(MARKS).map(m => m.replace("\uFE0F", "") + "\uFE0F?").join("|") + ") ?", "gu");
export const markIcon = m => { const [n, c] = (MARKS[m] ?? MARKS[m + "\uFE0F"] ?? MARKS[m.replace("\uFE0F", "")] ?? "").split(" "); return n ? icon(n, c) : ""; };
export const marks = html => html.replace(markRe, (_, m) => { const i = markIcon(m); return i && i + " "; }).replace(/(\d)\uFE0F?\u20E3/g, "$1.");

/* Les playlists faites par Lyrathek commencent par un émoji dans les applications, pas ici */
const OURS = /^(🔁|🕰|🆕|🎲|🌍|🎄|🥂|💘|🐣|🎶|☀|🎃)\uFE0F? /u;
export const isAuto = name => OURS.test(name ?? "");
export const plainName = name => String(name ?? "").replace(OURS, "");
