// The sign-in page: one "Angemeldet bleiben" above the three ways (ORCID, passkey, e-mail and password) holds for
// each of them. The box copies its state into the hidden field "remember" of every form, also when the browser
// restores a ticked box on the way back.
(function () {
  "use strict";
  var box = document.querySelector("[data-remember-all]");
  if (!box) return;
  function copy() {
    document.querySelectorAll("input[data-remember-copy]").forEach(function (field) {
      field.value = box.checked ? "1" : "0";
    });
  }
  box.addEventListener("change", copy);
  window.addEventListener("pageshow", copy);
  copy();
})();
