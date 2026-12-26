/* Écoute au micro : l'extrait part ensuite vers Shazam */
import { $ } from "../common/dom.js";
import { T } from "../common/i18n.js";
import { onReset } from "../common/session.js";
import { audio } from "../player/player.js";
import { stopPreview } from "../feed/preview.js";
import { upload } from "./uploads.js";

const SECONDS = 20;       // plus long = plus d'extraits à essayer si c'est bruité
let recorder = null, stream = null, timer = null, cancelled = false;
$("#listenBtn").addEventListener("click", startRec);
$("#recStop").addEventListener("click", () => stopRec(false));
$("#recCancel").addEventListener("click", () => stopRec(true));
$("#rec").addEventListener("cancel", () => stopRec(true));      // touche Échap
onReset(() => stopRec(true));

async function startRec() {
  if (!navigator.mediaDevices || !window.MediaRecorder) {
    alert(T`Ton navigateur ne permet pas d'enregistrer. Utilise plutôt « Extrait » avec un enregistrement fait par l'appareil photo ou le dictaphone.`);
    return;
  }
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false } }); }
  catch (e) { alert(T`Accès au micro refusé. Autorise le micro pour ce site dans les réglages du navigateur.`); return; }
  const types = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"];
  const mime = types.find(t => MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(t)) || "";
  const chunks = [];
  recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
  recorder.ondataavailable = e => e.data.size && chunks.push(e.data);
  recorder.onstop = async () => {
    stream.getTracks().forEach(t => t.stop());
    $("#rec").close();
    if (cancelled || !chunks.length) return;
    const type = (recorder.mimeType || mime || "audio/webm");
    await upload(new Blob(chunks, { type }), type);
  };
  audio.pause(); stopPreview();                   // ne pas reconnaître sa propre musique
  cancelled = false;
  recorder.start(1000);
  $("#rec").showModal();
  const t0 = Date.now();
  const tick = () => {
    const el = (Date.now() - t0) / 1000;
    $("#ring").style.setProperty("--p", Math.min(100, el / SECONDS * 100));
    $("#recLeft").textContent = Math.max(0, Math.ceil(SECONDS - el));
    if (el >= SECONDS) stopRec(false); else timer = setTimeout(tick, 200);
  };
  tick();
}
function stopRec(cancel) {
  cancelled = cancel;
  clearTimeout(timer);
  if (recorder && recorder.state !== "inactive") recorder.stop();
  else $("#rec").close();
}
