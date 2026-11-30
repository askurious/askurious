// Deleting an account (accounts/delete.html) (architecture review 2026-11-29, E9). Loaded only by that page after app.js, whose helpers it uses (de_en, flash,
// csrfToken ...). The code is moved unchanged from app.js.

// Deleting an account (accounts/delete.html): the red button works only once the name of the account is typed,
// case and spaces aside, as the server compares it; without the script the server alone checks (UI audit W85)
document.querySelectorAll("[data-match-name]").forEach(function (input) {
  var form = input.form, button = form && form.querySelector("[data-match-button]"), hint = form && form.querySelector("[data-match-hint]");
  if (!button) return;
  var norm = function (v) { return v.split(/\s+/).filter(Boolean).join(" ").toLowerCase(); };
  function check() {
    var ok = norm(input.value) === norm(input.dataset.matchName);
    button.disabled = !ok;
    if (hint) hint.hidden = ok;
  }
  input.addEventListener("input", check);
  check();
});
