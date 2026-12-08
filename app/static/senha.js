// Show or hide the password on the login page.
(function () {
  var input = document.getElementById("password");
  var button = document.getElementById("mostrar");
  button.hidden = false;
  function show(visible) {
    input.type = visible ? "text" : "password";
    button.textContent = visible ? "Ocultar" : "Mostrar";
    button.setAttribute("aria-pressed", visible);
  }
  button.addEventListener("click", function () { show(input.type === "password"); });
  // Send it as a password field, so the browser offers to save it as one.
  input.form.addEventListener("submit", function () { show(false); });
})();
