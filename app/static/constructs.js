// The page of a construct (constructs/detail.html): inserting it into a block of a survey (architecture review 2026-11-29, E9). Loaded only by that page after app.js, whose helpers it uses (de_en, flash,
// csrfToken ...). The code is moved unchanged from app.js.

// Konstrukte detail page: insert into the chosen block
(function () {
  var form = document.querySelector("[data-insert-form]");
  if (!form) return;
  var select = form.querySelector("[data-insert-block]");
  function sync() { form.action = select.value; }
  select.addEventListener("change", sync);
  sync();
})();
