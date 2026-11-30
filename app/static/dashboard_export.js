// The export of the dashboards (dashboard/export.html): tick or untick every survey (architecture review 2026-11-29, E9). Loaded only by that page after app.js, whose helpers it uses (de_en, flash,
// csrfToken ...). The code is moved unchanged from app.js.

// Buttons that tick or untick every box of a name in their form (data-check-all="survey", data-check-none="survey")
document.addEventListener("click", function (e) {
  var el = e.target.closest && e.target.closest("[data-check-all], [data-check-none]");
  if (!el || !el.form) return;
  var on = el.hasAttribute("data-check-all"), name = el.getAttribute(on ? "data-check-all" : "data-check-none");
  el.form.querySelectorAll('input[type="checkbox"]').forEach(function (box) { if (box.name === name && !box.disabled) box.checked = on; });
});
