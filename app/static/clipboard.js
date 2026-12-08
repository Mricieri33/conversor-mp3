"use strict";

const input = document.getElementById("url");
const notice = document.getElementById("aviso");

function say(message) {
  notice.textContent = message;
  notice.hidden = !message;
}

document.getElementById("colar").addEventListener("click", async () => {
  try {
    // Only available on HTTPS or localhost, and the user may refuse it.
    const text = (await navigator.clipboard.readText()).trim();
    if (!text) throw new Error("empty clipboard");
    input.value = text;
    say("");
  } catch {
    say("Não deu para colar pelo botão. Toque no campo e cole manualmente.");
    input.focus();
  }
});

// Clear the field once the server has taken the request.
document.body.addEventListener("htmx:afterRequest", (event) => {
  if (!event.detail.successful) return;
  if (event.detail.elt.tagName === "FORM") input.value = "";
  say("");
});

for (const name of ["htmx:sendError", "htmx:responseError"]) {
  document.body.addEventListener(name, () => say("Sem resposta do servidor. Aguarde e tente novamente."));
}
