// "Kategorisieren" (templates/surveys/coding.html, coding_second.html; app/coding.py): a tick saves its row at once
// (all participations with that text), the keys 1 to 9 tick the categories of the row in focus, the search and the
// filters ("nur noch offene", "nur „neu prüfen“") work here on the page. Without the script every row has its own button.
(function () {
  document.querySelectorAll("[data-coding-split-pick]").forEach(function (pick) {
    // "Aufteilen": one form per category, the list in each of them shows the form of the category picked
    pick.addEventListener("change", function () {
      var shown = null;
      document.querySelectorAll("[data-coding-split]").forEach(function (f) {
        f.hidden = f.dataset.codingSplit !== pick.value;
        if (!f.hidden) shown = f;
      });
      if (shown) { var p = shown.querySelector("[data-coding-split-pick]"); p.value = pick.value; p.focus(); }
    });
  });
  document.querySelectorAll("[data-coding]").forEach(function (box) {
    var rows = Array.prototype.slice.call(box.querySelectorAll("[data-coding-row]"));
    if (!rows.length) return;
    var search = box.querySelector("[data-coding-search]"), onlyOpen = box.querySelector("[data-coding-open]");
    var onlyRecheck = box.querySelector("[data-coding-recheck]"), progress = box.querySelector("[data-coding-progress]");
    function isOpen(row) { return !row.querySelector("input[name=cat]:checked:not([value=''])"); }
    function count() {
      if (!progress) return;
      var k = rows.filter(function (r) { return !isOpen(r); }).length;
      progress.textContent = de_en(k + " von " + rows.length + " kategorisiert", k + " of " + rows.length + " categorised");
    }
    function filter() {
      var q = search ? search.value.trim().toLowerCase() : "";
      rows.forEach(function (r) {
        r.hidden = (q && r.dataset.text.indexOf(q) < 0) || (onlyOpen && onlyOpen.checked && !r.classList.contains("is-open")) ||
                   (onlyRecheck && onlyRecheck.checked && !r.classList.contains("is-recheck"));
      });
    }
    // one save per row at a time: a tick while the last one is under way is sent after it, with the row as it is
    // then (two saves of the same participations at once would meet on the same rows, and the second be refused)
    function save(row) {
      if (row.saving) { row.again = true; return; }
      row.saving = true;
      var form = row.querySelector("form");
      var done = function () { row.saving = false; if (row.again) { row.again = false; save(row); } };
      row.classList.add("is-saving");
      fetch(form.action, { method: "POST", body: new FormData(form), headers: { "Accept": "application/json" }, credentials: "same-origin" })
        .then(function (r) { return r.json().then(function (data) { return { ok: r.ok, data: data }; }); })
        .then(function (res) {
          row.classList.remove("is-saving");
          if (!res.ok || res.data.status !== "saved") { row.classList.add("is-error"); say(res.data.message || de_en("Nicht gespeichert", "Not saved")); done(); return; }
          row.classList.remove("is-error", "is-recheck");
          row.querySelectorAll(".is-suggested").forEach(function (c) { c.classList.remove("is-suggested"); });
          var hint = row.querySelector(".coding-ai");
          if (hint) hint.remove();
          row.classList.toggle("is-open", isOpen(row));
          count();
          done();
        })
        .catch(function () { row.classList.remove("is-saving"); row.classList.add("is-error"); say(de_en("Nicht gespeichert", "Not saved")); done(); });
    }
    rows.forEach(function (row) {
      row.addEventListener("change", function (e) { if (e.target.name === "cat") save(row); });
      row.addEventListener("keydown", function (e) {
        if (e.target.matches("input[type=search], input[type=text], textarea") || e.ctrlKey || e.metaKey || e.altKey) return;
        var n = parseInt(e.key, 10);
        if (!(n >= 1 && n <= 9)) return;
        var input = row.querySelectorAll("input[name=cat]:not([value=''])")[n - 1];
        if (!input) return;
        e.preventDefault();
        input.checked = input.type === "radio" ? true : !input.checked;
        save(row);
      });
    });
    if (search) search.addEventListener("input", filter);
    if (onlyOpen) onlyOpen.addEventListener("change", filter);
    if (onlyRecheck) onlyRecheck.addEventListener("change", filter);
  });
})();
