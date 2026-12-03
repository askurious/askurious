// "Meine Befragungen" (dashboard/index.html): the section of example surveys (architecture review 2026-11-29, E9). Loaded only by that page after app.js, whose helpers it uses (de_en, flash,
// csrfToken ...). The code is moved unchanged from app.js.

// "Meine Befragungen": the section of example surveys stays as one left it, open or folded, in this browser; without
// a choice the server decides (open while one has no survey of one's own; demo-befragungen-konzept.md, 2b)
(function () {
  var section = document.querySelector("[data-dash-examples]");
  if (!section) return;
  try { var kept = localStorage.getItem("dash-examples"); if (kept) section.open = kept === "open"; } catch (e) { /* storage blocked (private window): this visit only */ }
  section.addEventListener("toggle", function () {
    try { localStorage.setItem("dash-examples", section.open ? "open" : "closed"); } catch (e) { /* this visit only */ }
  });
})();
