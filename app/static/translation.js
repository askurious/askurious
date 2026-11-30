// Translation page (app/translations.py): a translation is saved when its field is left; filters by status;
// "Alles Offene mit KI übersetzen" asks the server for one chunk after the other until nothing is open, the
// open fields shimmer violet meanwhile, then the page comes back with the translations.
(function () {
  var page = document.querySelector("[data-tr-page]");
  if (!page) return;
  var csrf = csrfToken();
  var labels = de_en({missing: "fehlt", changed: "zu prüfen", ai: "KI, ungeprüft", ok: "übersetzt", validated: "validierte Fassung"},
                     {missing: "missing", changed: "to check", ai: "AI, unchecked", ok: "translated", validated: "validated version"});
  // rows without a field for this person (texts only admins change, data-tr-locked) are not the AI's for them
  var FOR_AI = '[data-tr-row][data-status="missing"]:not([data-tr-locked]), [data-tr-row][data-status="changed"][data-ai="1"]:not([data-tr-locked])';
  function setCounts(counts) {
    Object.keys(counts).forEach(function (k) {
      document.querySelectorAll('[data-tr-count="' + k + '"]').forEach(function (el) { el.textContent = counts[k]; });
    });
    // what the AI would translate: what is missing, and its own translations whose source changed (not the
    // ones a person wrote or confirmed; translations.pending)
    var open = document.querySelectorAll(FOR_AI).length;
    document.querySelectorAll('[data-tr-count="open"]').forEach(function (el) { el.textContent = open; });
    var ai = page.querySelector("[data-tr-ai]");
    if (ai) ai.disabled = !open;
  }
  function setStatus(row, status, label) {
    row.dataset.status = status;
    if (status === "ai" || status === "ok") row.dataset.ai = status === "ai" ? "1" : "0";
    var badge = row.querySelector("[data-tr-status]");
    badge.className = "tr-status is-" + status;
    badge.textContent = label || labels[status];
    var diff = row.querySelector(".tr-diff");
    if (diff && status !== "changed") diff.hidden = true;
  }
  document.querySelectorAll("textarea[data-unit]").forEach(function (box) {
    var saved = box.value;
    box.addEventListener("change", function () {
      if (box.value === saved) return;
      var row = box.closest("[data-tr-row]"), body = new FormData();
      body.append("unit", box.dataset.unit); body.append("path", box.dataset.path);
      body.append("text", box.value); body.append("csrf_token", csrf);
      row.classList.add("is-saving");
      saveState(row, "busy", "", box);  // the head of the page says it too (S2), each row a source of its own
      fetch(page.dataset.save, {method: "POST", body: body, credentials: "same-origin"})
        .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
        .then(function (d) {
          saved = box.value; setStatus(row, d.status, d.label); setCounts(d.counts);
          saveState(row, "ok", de_en("Gespeichert " + saveClock(), "Saved " + saveClock()));
        })
        .catch(function () {
          setStatus(row, row.dataset.status, de_en("nicht gespeichert", "not saved")); row.querySelector("[data-tr-status]").classList.add("is-error");
          saveState(row, "error", de_en("Übersetzung nicht gespeichert: keine Verbindung zum Server, oder die Anmeldung ist abgelaufen.",
                                        "Translation not saved: no connection to the server, or the sign-in has expired."));
        })
        .finally(function () { row.classList.remove("is-saving"); });
    });
  });
  var filter = "all";
  function applyFilter() {
    document.querySelectorAll("[data-tr-row]").forEach(function (row) {
      row.hidden = filter !== "all" && row.dataset.status !== filter;
    });
    document.querySelectorAll("[data-tr-unit]").forEach(function (u) { u.hidden = !u.querySelector("[data-tr-row]:not([hidden])"); });
    document.querySelectorAll("[data-tr-group]").forEach(function (g) { g.hidden = !g.querySelector("[data-tr-unit]:not([hidden])"); });
  }
  page.querySelectorAll("[data-tr-filter]").forEach(function (chip) {
    chip.addEventListener("click", function () {
      filter = chip.dataset.trFilter;
      page.querySelectorAll("[data-tr-filter]").forEach(function (c) { c.classList.toggle("is-on", c === chip); c.setAttribute("aria-pressed", c === chip ? "true" : "false"); });
      applyFilter();
    });
  });
  var aiButton = page.querySelector("[data-tr-ai]"), say = page.querySelector("[data-tr-ai-status]");
  if (!aiButton) return;
  aiButton.addEventListener("click", function () {
    // In the field what the AI writes is what participants read at once, before anyone has looked at it
    // (data-tr-live): asked before, as every step that cannot be taken back
    var sure = aiButton.hasAttribute("data-tr-live")
      ? window.askConfirm({title: de_en("Die Befragung läuft: jetzt mit KI übersetzen?", "The survey is running: translate with AI now?"),
                           note: de_en("Die Übersetzungen sind sofort für Teilnehmende sichtbar, bevor jemand sie geprüft hat.",
                                       "The translations are visible to participants at once, before anyone has checked them."),
                           ok: de_en("Übersetzen", "Translate")})
      : Promise.resolve(true);
    sure.then(function (yes) { if (yes) translate(); });
  });
  function translate() {
    var rows = document.querySelectorAll(FOR_AI);
    rows.forEach(function (r) { r.classList.add("is-ai-working"); });
    aiButton.disabled = true;
    var total = rows.length, done = 0;
    say.textContent = de_en("Die KI übersetzt " + total + " Texte …", "The AI translates " + total + " texts …");
    function next() {
      var body = new FormData();
      body.append("csrf_token", csrf);
      window.aiFetch(page.dataset.ai, {method: "POST", body: body, credentials: "same-origin"})
        .then(function (r) { return r.json().then(function (d) { return {ok: r.ok, d: d}; }); })
        .then(function (res) {
          if (!res.ok) throw new Error(res.d.error || de_en("Fehler", "Error"));
          done += res.d.done;
          if (res.d.left > 0 && res.d.done > 0) {
            say.textContent = de_en("Die KI übersetzt … " + done + " von " + total + " fertig", "The AI translates … " + done + " of " + total + " done");
            next();
          } else {
            say.textContent = de_en(done + " Texte übersetzt. Die Seite lädt neu …", done + " texts translated. The page reloads …");
            window.location.reload();
          }
        })
        .catch(function (e) {
          rows.forEach(function (r) { r.classList.remove("is-ai-working"); });
          aiButton.disabled = false;
          say.textContent = (done ? de_en(done + " Texte übersetzt, dann: ", done + " texts translated, then: ") : "")
            + (e.message || de_en("Die KI ist gerade nicht erreichbar.", "The AI cannot be reached right now."));
          if (done) window.setTimeout(function () { window.location.reload(); }, 2500);
        });
    }
    next();
  }
})();
