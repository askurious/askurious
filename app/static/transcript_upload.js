// Correcting a transcript (interview/transcript.html): an audio file chosen but not uploaded yet (architecture review
// 2026-11-29, E9). Loaded only by that page after app.js, whose helpers it uses. The code is moved unchanged from app.js.

// A file chosen in an upload form but not sent yet: the form says so ([data-upload-pending]) and its button becomes
// the page's main one, because choosing a file alone uploads nothing (user report 2026-11-17: a corrected transcript
// was chosen and never arrived).
document.addEventListener("change", function (e) {
  var input = e.target;
  if (!input.matches || !input.matches('input[type="file"]') || !input.form) return;
  var note = input.form.querySelector("[data-upload-pending]");
  if (!note) return;
  var chosen = !!(input.files && input.files.length);
  note.hidden = !chosen;
  var button = input.form.querySelector("button:not([type=button])");
  if (button) button.classList.toggle("button-secondary", !chosen);
});
