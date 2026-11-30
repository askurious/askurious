// The glossary (learning/glossary.html): the search (architecture review 2026-11-29, E9). Loaded only by that page after app.js, whose helpers it uses (de_en, flash,
// csrfToken ...). The code is moved unchanged from app.js.

// Glossary page (learning/glossary.html): the search field hides every term and decision that does not contain
// the typed words, and every section left empty (concept „Lernhilfen: dritte Runde“, F6).
(function () {
  var field = document.querySelector("[data-learn-search]");
  if (!field) return;
  var none = document.querySelector("[data-learn-search-none]");
  field.addEventListener("input", function () {
    var words = field.value.toLowerCase().split(/\s+/).filter(Boolean), any = false;
    document.querySelectorAll("[data-learn-section]").forEach(function (section) {
      var shown = 0;
      section.querySelectorAll(".learn-glossary dt").forEach(function (dt) {
        var dd = dt.nextElementSibling, text = (dt.textContent + " " + (dd ? dd.textContent : "")).toLowerCase();
        var hit = words.every(function (w) { return text.indexOf(w) >= 0; });
        dt.hidden = !hit;
        if (dd) dd.hidden = !hit;
        if (hit) shown += 1;
      });
      // the groups of "Entscheidungen" (Planen, Erheben, Analyse): a heading goes with its list (H3, fünfte Runde)
      section.querySelectorAll("h3 + .learn-glossary").forEach(function (list) {
        list.previousElementSibling.hidden = !list.querySelector("dt:not([hidden])");
      });
      section.hidden = shown === 0;
      if (shown) any = true;
    });
    if (none) none.hidden = any;
  });
})();
