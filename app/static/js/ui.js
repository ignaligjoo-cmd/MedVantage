/* Tiny local UI behaviors; no Bootstrap JavaScript or network dependency. */
document.addEventListener("click", (event) => {
  const closeButton = event.target.closest('[data-bs-dismiss="alert"]');
  if (!closeButton) return;
  const alert = closeButton.closest(".alert");
  if (alert) alert.remove();
});
