/* Un petit menu qui s'ouvre sous son bouton, et se ferme d'un clic ailleurs, avec Échap ou en le quittant */
export function popup(button, box) {
  const isOpen = () => !box.classList.contains("hidden");
  const show = on => { box.classList.toggle("hidden", !on); button.setAttribute("aria-expanded", String(on)); };
  button.addEventListener("click", () => show(!isOpen()));
  document.addEventListener("click", e => { if (!button.contains(e.target) && (!box.contains(e.target) || e.target.closest(".mi"))) show(false); });
  document.addEventListener("keydown", e => {
    if (e.key !== "Escape" || !isOpen()) return;
    if (box.contains(document.activeElement)) button.focus();
    show(false);
  });
  box.addEventListener("focusout", e => { if (e.relatedTarget && !box.contains(e.relatedTarget) && !button.contains(e.relatedTarget)) show(false); });
  return () => show(false);
}
