/* Le mode d'emploi « Écouter Lyrathek » : sur l'accueil, puis dans l'onglet Écouter */
import { copyFrom } from "../common/clipboard.js";
import { $, each } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { onReset, onStart } from "../common/session.js";

function place(inApp) {
  $(inApp ? "#appGuide" : "#guideHome").append($(".guide"));
  $("#guideTitle").textContent = inApp ? T`En 3 étapes` : T`Écouter Lyrathek en 3 étapes`;
  $("#guideSub").textContent = inApp ? T`Pour écouter sans réseau, ou depuis une autre application que le navigateur.`
                                     : T`Une fois ton compte créé, la musique s'écoute sur ce site ou dans une application.`;
}
onStart(() => place(true));
onReset(() => place(false));

function showSystem(os) {
  each(".ostab", b => b.classList.toggle("on", b.dataset.os === os));
  each("[data-pane]", p => p.classList.toggle("hidden", p.dataset.pane !== os));
}
each(".ostab", b => b.addEventListener("click", () => showSystem(b.dataset.os)));
const touchMac = /Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1;   // iPad « version ordinateur »
showSystem(/android/i.test(navigator.userAgent) ? "and" : /iPhone|iPad|iPod/.test(navigator.userAgent) || touchMac ? "ios" : "pc");

const hide = (...ids) => ids.forEach(id => $(id).classList.add("hidden"));
const url = $("#srvUrl").textContent.trim();
$("#copySrv").addEventListener("click", () => copyFrom($("#copySrv"), url));
if (!$("#playerBtn").getAttribute("href")) hide("#playerBtn", "#playerHint");
if (url) drawQr();
else {                                           // LYRA_LISTEN_URL n'est pas remplie
  hide("#srvField", "#srvOther", "#srvQr", "#srvQrHint");
  $("#srvNone").classList.remove("hidden");
}

/* Le QR code sert depuis un ordinateur ; sans lui, l'adresse reste à taper */
function drawQr() {
  const noQr = () => hide("#srvQr", "#srvQrHint");
  const script = document.createElement("script");
  script.src = new URL("../../vendor/qrcode.min.js", import.meta.url);
  script.onload = () => {
    try { new window.QRCode($("#srvQr"), { text: url, width: 150, height: 150, colorDark: "#05060f", colorLight: "#ffffff" }); }
    catch (e) { noQr(); }
  };
  script.onerror = noQr;
  document.head.append(script);
}
