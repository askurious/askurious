// Reach (TURF), templates/surveys/_turf.html and app/turf_view.py: "Reichweite berechnen", "Übernehmen" and the saved
// scenarios fetch the section alone and put it in place, the page does not load again. MaxDiff: the section of the page
// of the analysis (turf_part); multiple choice: the dialog of the question on the results page, whose content comes
// from its own address when the dialog opens. Computing waits for the button: a search over all combinations takes
// seconds, so a tick alone computes nothing.
(function () {
  "use strict";
  var seq = {};
  var POOL = ["source", "all", "drop", "gewichtet", "markierte"];  // the data pool of the page goes along

  function params(form, by) {
    var p = new URLSearchParams();
    new FormData(form).forEach(function (v, k) { p.append(k, v); });
    if (by && by.name) p.append(by.name, by.value);
    p.delete("turf_part");
    return p;
  }

  function status(fold, text) {
    var box = fold.querySelector(".turf-status");
    if (box) box.textContent = text;
  }

  function failed(fold) {
    fold.removeAttribute("aria-busy");
    status(fold, de_en("Das hat nicht geklappt. Bitte die Seite neu laden.", "That did not work. Please reload the page."));
  }

  function load(fold, p, after) {
    var id = fold.dataset.turfItem, url = fold.dataset.turfUrl, maxdiff = fold.dataset.turfKind === "maxdiff";
    var n = seq[id] = (seq[id] || 0) + 1;
    p = new URLSearchParams(p);
    p.delete("turf_part");
    var page = url + "?" + p.toString();
    if (maxdiff) p.set("turf_part", id);
    fold.setAttribute("aria-busy", "true");
    status(fold, de_en("Wird berechnet …", "Computing …"));
    return fetch(url + "?" + p.toString(), { credentials: "same-origin", cache: "no-store", headers: { "X-Requested-With": "fetch" } })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.text(); })
      .then(function (html) {
        if (n !== seq[id]) return;
        var box = document.createElement("div");
        box.innerHTML = html.trim();
        var fresh = box.querySelector("[data-turf-item]");
        if (!fresh) throw new Error("no section");
        fold.replaceWith(fresh);
        if (maxdiff) {
          try { history.replaceState(history.state, "", page + "#turf-" + id); } catch (e) { /* only the address */ }
        }
        var title = fresh.querySelector(".turf-title");
        if (title) title.focus();
        if (after) after(fresh);
      })
      .catch(function () { if (n === seq[id]) failed(fold); });
  }

  function pool() {
    var here = new URLSearchParams(location.search), p = new URLSearchParams();
    POOL.forEach(function (k) { here.getAll(k).forEach(function (v) { p.append(k, v); }); });
    return p;
  }

  document.addEventListener("submit", function (e) {
    var form = e.target, fold = form.closest && form.closest("[data-turf-item]");
    if (!fold || e.defaultPrevented) return;
    e.preventDefault();
    if (form.classList.contains("turf-form")) {
      load(fold, params(form, e.submitter));
      return;
    }
    // saving, deleting and taking back the saved scenarios: in the background, then the section anew
    var body = new FormData(form);
    if (e.submitter && e.submitter.name) body.append(e.submitter.name, e.submitter.value);
    fetch(form.action, { method: "POST", body: body, credentials: "same-origin",
                         headers: { "X-Requested-With": "fetch", Accept: "application/json" } })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (j) {
        var own = fold.querySelector(".turf-form"), p = own ? params(own, null) : pool();
        p.delete("turf_load");
        if (j.load !== null && j.load !== undefined) { p.set("turf", fold.dataset.turfItem); p.set("turf_load", j.load); }
        load(fold, p, j.message ? function (fresh) { status(fresh, j.message); } : null);
      })
      .catch(function () { failed(fold); });
  });

  document.addEventListener("click", function (e) {
    // a button outside the form (form="turf-form-…"): the browser sends it with the form, submitter included
    var a = e.target.closest && e.target.closest("[data-turf-load]");
    var fold = a && a.closest("[data-turf-item]");
    if (fold && !e.ctrlKey && !e.metaKey && !e.shiftKey && e.button === 0) {
      e.preventDefault();
      load(fold, new URLSearchParams(a.search));
      return;
    }
    // the dialog of a multiple choice question: its content when it opens
    var opener = e.target.closest && e.target.closest("[data-turf-open]");
    if (!opener) return;
    var slot = document.getElementById(opener.dataset.dialogOpen);
    slot = slot && slot.querySelector("[data-turf-slot]");
    if (!slot || slot.dataset.loaded) return;
    slot.dataset.loaded = "1";
    fetch(opener.dataset.turfOpen + "?" + pool().toString(), { credentials: "same-origin", cache: "no-store", headers: { "X-Requested-With": "fetch" } })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.text(); })
      .then(function (html) { slot.innerHTML = html; })
      .catch(function () { delete slot.dataset.loaded; });
  });
})();
