// The page "Interviews" (interview/interviews.html): the rights of an interviewer link and the recordings in folds
// (architecture review 2026-11-29, E9). Loaded only by that page after app.js, whose helpers it uses (de_en, flash,
// csrfToken ...). The code is moved unchanged from app.js.

// The rights of an interviewer link (page "Interviews"): recording and transcribing only with "darf Interviews
// führen"; switched off with it, the boxes are greyed and not sent (the server sets them off as well)
document.addEventListener("change", function (e) {
  var box = e.target;
  if (!box.matches || !box.matches("[data-iv-interview]") || !box.form) return;
  box.form.querySelectorAll("[data-iv-needs-interview]").forEach(function (el) { el.disabled = !box.checked; });
}, true);

// Recordings in a closed fold load nothing until it opens, then their length (app/webm_duration.py names it): a
// long list of interviews does not fetch every recording's head at once (Ralf, 2026-10-23).
document.addEventListener("toggle", function (e) {
  if (!e.target.open || !e.target.querySelectorAll) return;
  e.target.querySelectorAll("audio[data-preload-open][preload=none]").forEach(function (a) { a.preload = "metadata"; a.load(); });
}, true);

