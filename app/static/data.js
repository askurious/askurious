// The page "Export" (surveys/data.html): checking the seal chain and the counts of the current selection
// (architecture review 2026-11-29, E9). Loaded only by that page after app.js, whose helpers it uses (de_en, flash,
// csrfToken ...). The code is moved unchanged from app.js.

// "Jetzt prüfen" of the seal chain (tab "Export"): the block under the button opens at once and shows the result
// (surveys.seal_check renders it); without script the form is sent as before
(function () {
  document.querySelectorAll("[data-seal-check]").forEach(function (form) {
    var box = form.parentNode.querySelector("[data-seal-result]");
    if (!box || !window.fetch) return;
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var button = form.querySelector("button");
      box.hidden = false;
      box.classList.add("is-busy");
      box.textContent = de_en("Prüfe Kette, Zeitstempel und Teilnahmen …", "Checking chain, timestamps and participations …");
      if (button) button.disabled = true;
      fetch(form.action, {method: "POST", body: new FormData(form), credentials: "same-origin",
                          headers: {"X-Requested-With": "fetch"}})
        // an answer of the check itself (X-Seal-Result: the result, nothing to check, checked too often, an error on
        // the server) is shown as it is; anything else (signed out, no answer) gets its own sentence (pre-test 2026-10-20, 30)
        .then(function (r) {
          if (r.headers.get("X-Seal-Result")) return r.text();
          var err = new Error(r.status); err.status = r.status; throw err;
        })
        .then(function (html) { box.classList.remove("is-busy"); box.innerHTML = html; })
        .catch(function (err) {
          box.classList.remove("is-busy");
          box.textContent = err && err.status
            ? de_en("Die Prüfung ist fehlgeschlagen (Antwort {s}). Bitte die Seite neu laden, ggf. neu anmelden, und noch einmal versuchen.",
                    "The check failed (answer {s}). Please reload the page, sign in again if needed, and try again.").replace("{s}", err.status)
            : de_en("Der Server hat keine Antwort gegeben (Verbindung unterbrochen). Bitte die Seite neu laden und noch einmal versuchen.",
                    "The server gave no answer (connection lost). Please reload the page and try again.");
        })
        .then(function () { if (button) button.disabled = false; });
    });
  });
})();

// Counts must follow the export's current selection, including quality exclusions.
(function () {
  var box = document.querySelector("[data-export-counts]");
  if (!box) return;
  var form = box.closest("form"), version = 0, timer = null, running = null;
  // The count of a large survey runs in a report process (app/report_jobs.py): 202 with the job, polled until ready,
  // then read; a kept count answers at once (performance audit 2026-10-18, PERF-01).
  function counted(url, signal) {
    return fetch(url, { credentials: "same-origin", headers: { "X-Report-Poll": "1" }, signal: signal }).then(function (r) {
      if (r.status === 202) {
        var next = url.split("&_report_job=")[0] + "&_report_job=" + encodeURIComponent(r.headers.get("X-Report-Job") || "");
        return new Promise(function (done) { setTimeout(done, 1000); }).then(function () { return counted(next, signal); });
      }
      if (r.status === 204 && r.headers.get("X-Report-Ready") === "1") {
        return fetch(url, { credentials: "same-origin", signal: signal }).then(function (ready) {
          if (!ready.ok) throw new Error(ready.status); return ready.json();
        });
      }
      if (!r.ok) throw new Error(r.status);
      return r.json();
    });
  }
  function soon() {  // a few clicks in a row ask once, and an older question is given up
    clearTimeout(timer);
    timer = setTimeout(update, 400);
  }
  function update() {
    var mine = ++version, line = box.querySelector("[data-count-line]");
    if (running) running.abort();
    running = window.AbortController ? new AbortController() : null;
    var sources = Array.prototype.filter.call(form.querySelectorAll('[name="source"]'), function (c) { return c.checked; });
    if (!sources.length) { var real = form.querySelector('[name="source"][value="real"]'); real.checked = true; sources = [real]; }
    var sourceSummary = form.querySelector("[data-pool-source-summary]");
    if (sourceSummary) sourceSummary.textContent = sources.map(function (c) { return c.closest("label").textContent.trim(); }).join(", ") +
      (form.querySelector('[name="all"]').checked ? de_en(", auch abgebrochene", ", also broken-off ones") : "");
    var summary = box.querySelector(".used-data");
    var used = sources.map(function (c) { return c.closest("label").textContent.trim(); }).join(", ");
    // German starts the phrase after the colon with a capital, English keeps lower case (pre-test 2026-10-20, 12)
    summary.textContent = de_en("Verwendete Daten: ", "Data used: ") + de_en(used.charAt(0).toUpperCase() + used.slice(1), used) +
      (form.querySelector('[name="all"]').checked ? de_en(" · auch abgebrochene Teilnahmen", " · including broken-off participations") : de_en(" · nur abgeschlossene Teilnahmen", " · completed participations only")) +
      (form.querySelector('[name="drop"]:checked').value === "1" ? de_en(" · Markierte ausgeschlossen", " · Marked participations excluded") : de_en(" · Markierte einbezogen", " · Marked participations included")) + de_en(" · ungewichtet", " · unweighted");
    line.setAttribute("aria-busy", "true");  // said once the count is in (UI/UX audit 2026-10-16, 31)
    line.textContent = de_en("Exportumfang wird berechnet …", "Calculating export selection …");
    counted(box.dataset.url + "?" + new URLSearchParams(new FormData(form)).toString(), running ? running.signal : undefined)
      .then(function (counts) {
        if (mine !== version) return;
        line.removeAttribute("aria-busy");
        line.textContent = de_en("Export: ", "Export: ") + counts.included + de_en(" Teilnahmen · ", " participations · ") +
          counts.marked + de_en(" markiert · ", " marked · ") +
          (form.querySelector('[name="drop"]:checked').value === "1" ? de_en("Markierte ausgeschlossen", "Marked participations excluded") : de_en("Markierte einbezogen", "Marked participations included")) +
          de_en(" · ungewichtet", " · unweighted");
        modelLine(counts.models || []);
      }).catch(function () { if (mine === version) { line.removeAttribute("aria-busy"); line.textContent = de_en("Fallzahl nicht erreichbar. Seite neu laden, um die Auswahl zu prüfen.", "Count unavailable. Reload the page to check the selection."); } });
  }
  // Which columns of stored models the data set carries (export.model_state): per question HB and segments, and
  // which estimate is out of date or made for other data sources, with the way to the results page.
  function modelLine(models) {
    var line = box.querySelector("[data-model-line]");
    if (!line) return;
    var names = { hb: "HB", lc: de_en("Segmente", "segments") };
    function list(state) {
      var by = {}, order = [];
      models.forEach(function (m) {
        if (m.state !== state) return;
        if (!by[m.code]) { by[m.code] = []; order.push(m.code); }
        by[m.code].push(names[m.model] || m.model);
      });
      return order.map(function (code) { return code + " (" + by[code].join(", ") + ")"; }).join(", ");
    }
    var current = list("current"), stale = list("stale"), other = list("other");
    line.textContent = "";
    line.hidden = !models.length;
    if (!models.length) return;
    var text = current ? de_en("Modellwerte je Person im Datensatz: ", "Model values per person in the data set: ") + current + "." : "";
    if (stale) text += (text ? " " : "") + de_en("Nicht enthalten, weil die Schätzung veraltet ist: ", "Not included because the estimate is out of date: ") + stale + ".";
    if (other) text += (text ? " " : "") + de_en("Nicht enthalten, weil für andere Datenquellen geschätzt: ", "Not included because estimated for other data sources: ") + other + ".";
    line.appendChild(document.createTextNode(text + " "));
    if (stale || other) {
      var link = document.createElement("a");
      link.href = line.dataset.resultsUrl;
      link.textContent = de_en("Auf der Ergebnisseite neu schätzen", "Estimate again on the results page");
      line.appendChild(link);
    }
  }
  form.addEventListener("change", soon);
  update();
})();
