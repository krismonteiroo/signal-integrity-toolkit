/* Escape closes the help dialog.
 *
 * A key press is not a Dash input, so this cannot be a callback. It clicks
 * the dialog's own close button rather than hiding the dialog itself, so
 * there is still exactly one piece of code deciding what "closed" means -
 * the callback behind that button.
 */
document.addEventListener("keydown", function (event) {
  if (event.key !== "Escape") {
    return;
  }
  const modal = document.getElementById("help-modal");
  if (!modal || modal.style.display === "none") {
    return;
  }
  const close = document.getElementById("help-close");
  if (close) {
    close.click();
  }
});
