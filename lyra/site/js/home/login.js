/* La page d'accueil : connexion et inscription */
import { api } from "../common/api.js";
import { $, each } from "../common/dom.js";
import { onReset, onStart, resetSession, startSession } from "../common/session.js";

let signupOpen = false;
export function showLogin(tab, signup = signupOpen) {
  signupOpen = signup;
  $("#app").classList.add("hidden"); $("#topbar").classList.add("hidden");
  $("#login").classList.remove("hidden");
  showForm(tab);
}
function showForm(which) {
  each("[data-auth]", b => b.classList.toggle("on", b.dataset.auth === which));
  $("#loginForm").classList.toggle("hidden", which !== "login");
  $("#signupForm").classList.toggle("hidden", which !== "signup" || !signupOpen);
  $("#signupOff").classList.toggle("hidden", which !== "signup" || signupOpen);
}
each("[data-auth]", b => b.addEventListener("click", () => showForm(b.dataset.auth)));

onStart(() => {
  $("#login").classList.add("hidden");
  $("#app").classList.remove("hidden"); $("#topbar").classList.remove("hidden");
  // le code d'invitation n'a plus rien à faire dans l'adresse
  if (location.search) history.replaceState(null, "", location.pathname);
});
onReset(() => {
  $("#loginForm").reset(); $("#signupForm").reset();
  $("#loginErr").textContent = $("#signupErr").textContent = "";
  showLogin("login");
});

$("#signupForm").addEventListener("submit", async e => {
  e.preventDefault();
  $("#signupErr").textContent = ""; $("#signupBtn").disabled = true;
  try {
    const r = await api("/api/signup", { body: { code: $("#sc").value, user: $("#su").value,
                                                  pass: $("#sp").value, birthday: $("#sb").value } });
    $("#sp").value = ""; startSession(r.user);
  } catch (err) { $("#signupErr").textContent = err.message; }
  finally { $("#signupBtn").disabled = false; }
});
$("#loginForm").addEventListener("submit", async e => {
  e.preventDefault();
  $("#loginErr").textContent = ""; $("#loginBtn").disabled = true;
  try {
    const r = await api("/api/login", { body: { user: $("#u").value, pass: $("#p").value } });
    $("#p").value = ""; startSession(r.user);
  } catch (err) { $("#loginErr").textContent = err.message; }
  finally { $("#loginBtn").disabled = false; }
});
each("#logout,#reloginBtn", b => b.addEventListener("click", async () => {
  try { await api("/api/logout", { body: {} }); } catch (e) {}
  resetSession();
}));
