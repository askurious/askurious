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

// "Texte hochladen" (interview/_texts_upload.html, app/interview/texts.py): one file per request, since the
// researchers' address takes 11 MB per request; each file gets a line with its identifier or why it was left out.
// Without refusals the page loads again and shows the new texts; with refusals the list stays until it is closed.
document.addEventListener("submit", function (e) {
  var form = e.target;
  if (!form.matches || !form.matches("[data-tx-upload]")) return;
  e.preventDefault();
  var input = form.querySelector('input[type="file"]'), list = form.querySelector("[data-tx-results]");
  var button = form.querySelector("button:not([type=button])");
  if (form.dataset.txDone) { location.reload(); return; }
  var files = Array.prototype.slice.call(input.files || []);
  if (!files.length) return;
  list.hidden = false;
  list.textContent = "";
  button.disabled = true;
  var refused = 0, added = 0;
  function line(text, bad) {
    var li = document.createElement("li");
    li.textContent = text;
    if (bad) li.className = "tx-refused";
    list.appendChild(li);
  }
  function next(i) {
    if (i >= files.length) {
      button.disabled = false;
      if (!refused) { location.reload(); return; }
      form.dataset.txDone = "1";
      button.textContent = de_en("Schließen", "Close");
      line(de_en("{n} hochgeladen, {m} nicht übernommen.", "{n} uploaded, {m} not taken.").replace("{n}", added).replace("{m}", refused));
      return;
    }
    var data = new FormData();
    data.append("csrf_token", csrfToken() || form.querySelector('[name="csrf_token"]').value);
    data.append("basis", form.querySelector('[name="basis"]').checked ? "1" : "");
    data.append("files", files[i], files[i].name);
    fetch(form.action, { method: "POST", body: data, credentials: "same-origin", headers: { "X-Requested-With": "fetch" } })
      .then(function (r) { return r.ok ? r.json() : Promise.reject(r.status); })
      .then(function (answer) {
        (answer.added || []).forEach(function (label) { added++; line(files[i].name + " → " + label); });
        (answer.refused || []).forEach(function (x) { refused++; line(files[i].name + ": " + x.reason, true); });
      })
      .catch(function () { refused++; line(files[i].name + ": " + de_en("nicht hochgeladen (zu groß oder keine Verbindung)", "not uploaded (too large or no connection)"), true); })
      .then(function () { next(i + 1); });
  }
  next(0);
});
