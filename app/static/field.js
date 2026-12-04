// The page "Datenerhebung" (surveys/field.html): the participation link with its language, the values of a parameter,
// the link label and the length of the field time (architecture review 2026-11-29, E9). Loaded only by that page after app.js, whose helpers it uses (de_en, flash,
// csrfToken ...). The code is moved unchanged from app.js.

// the allowed values of a parameter with many values or links per person show as a count; "bearbeiten" shows the list
document.addEventListener("click", function (e) {
  var b = e.target.closest && e.target.closest("[data-allowed-edit]");
  if (!b) return;
  var sum = b.closest("[data-allowed-sum]"), input = sum.parentNode.querySelector('input[name="param_allowed"]');
  sum.hidden = true; input.hidden = false; input.focus();
});

// "Datenerhebung" → "Teilnahmelink": the language picked next to the link goes into the link to copy, "Öffnen" and the
// QR code as ?lang= (was a table with a link per language)
document.querySelectorAll("[data-link-lang]").forEach(function (select) {
  var row = select.closest(".copy-row"), input = row.querySelector("[data-base]");
  var open = row.querySelector("[data-link-open]"), qr = row.querySelector("[data-link-qr]");
  var qrBase = qr && qr.getAttribute("href");
  select.addEventListener("change", function () {
    var base = input.getAttribute("data-base"), code = select.value;
    var url = code ? base + (base.indexOf("?") < 0 ? "?" : "&") + "lang=" + encodeURIComponent(code) : base;
    input.value = url;
    if (open) open.href = url;
    if (qr) qr.href = code ? qrBase + (qrBase.indexOf("?") < 0 ? "?" : "&") + "name=lang&value=" + encodeURIComponent(code) : qrBase;
  });
});

// Link label: live availability check; setting one asks for confirmation, then registers after 3 seconds
(function () {
  document.querySelectorAll("[data-label-form]").forEach(function (box) {
    var form = box.tagName === "FORM" ? box : box.closest("form");
    var input = box.querySelector("[data-label-input]");
    var state = box.querySelector("[data-label-state]");
    if (!form || !input) return;
    var timer = null, confirmed = false;
    function show(text, cls) { state.textContent = text; state.className = "small label-state " + (cls || "muted"); }
    input.addEventListener("input", function () {
      clearTimeout(timer);
      var value = input.value.trim().toLowerCase();
      if (!value) { show(""); return; }
      timer = setTimeout(function () {
        fetch(box.dataset.labelCheck + "?label=" + encodeURIComponent(value), { headers: { Accept: "application/json" } })
          .then(function (r) { return r.json(); })
          .then(function (d) {
            if (input.value.trim().toLowerCase() !== d.label) return;
            if (d.error) show(d.error, "bad"); else show(de_en("„" + d.label + "“ ist frei.", "“" + d.label + "” is free."), "ok");
          })
          .catch(function () {});
      }, 300);
    });
    form.addEventListener("submit", function (ev) {
      var value = input.value.trim().toLowerCase();
      if (confirmed || !value) return;
      ev.preventDefault();
      var submitter = ev.submitter;
      askConfirm({ title: de_en("Kurzname „" + value + "“ festlegen?", "Set the short name “" + value + "”?"), ok: de_en("Kurzname festlegen", "Set short name"),
                   note: de_en("Ein einmal genutzter Kurzname bleibt dauerhaft vergeben und lässt sich nicht zurücknehmen " +
                               "oder an eine andere Befragung weitergeben.",
                               "A short name once used stays taken for good and cannot be withdrawn or passed on to another survey.") }).then(function (yes) {
        if (!yes) return;
        var hidden = form.querySelector('input[name="confirm"]');
        if (!hidden) { hidden = document.createElement("input"); hidden.type = "hidden"; hidden.name = "confirm"; form.appendChild(hidden); }
        hidden.value = "1";
        var buttons = form.querySelectorAll("button");
        buttons.forEach(function (b) { b.disabled = true; });
        var left = 3;
        function tick() {
          if (left === 0) {
            confirmed = true;
            buttons.forEach(function (b) { b.disabled = false; });
            if (form.requestSubmit) form.requestSubmit(submitter || undefined); else form.submit();
            return;
          }
          show(de_en("Kurzname „" + value + "“ wird registriert … ", "Short name “" + value + "” is being registered … ") + left, "muted");
          left -= 1;
          setTimeout(tick, 1000);
        }
        tick();
      });
    });
  });
})();

// Field end: length of the field time in days, today and the end day included, shown next to the date ("(30 Tage)")
document.querySelectorAll("[data-days-from]").forEach(function (input) {
  var out = input.parentNode.querySelector("[data-days-out]");
  function update() {
    var from = new Date(input.dataset.daysFrom + "T00:00:00"), to = new Date(input.value + "T00:00:00");
    if (!out) return;
    if (!input.value || isNaN(to)) { out.textContent = ""; return; }
    var days = Math.round((to - from) / 86400000) + 1;  // today and the end day both count: today to today is 1 day
    out.textContent = "(" + (days === 1 ? de_en("1 Tag", "1 day") : de_en(days + " Tage", days + " days")) + ")";
  }
  input.addEventListener("input", update);
  input.addEventListener("change", update);
  update();
});

// Scans being read (surveys/_paper.html): the lines and bars follow every few seconds, as the transcription of an
// interview does; once nothing is read any more, a link loads the page with the new sheets (UX review 2026-12, E12).
(function () {
  var box = document.querySelector("[data-paper-progress]");
  if (!box || !window.fetch) return;
  var list = box.querySelector("[data-paper-lines]"), finished = box.querySelector("[data-paper-finished]");
  var shown = "";
  function draw(lines) {
    var now = JSON.stringify(lines);
    if (now === shown) return;  // the same words are not announced again (role=status)
    shown = now;
    list.textContent = "";
    lines.forEach(function (u) {
      var li = document.createElement("li"), text = document.createElement("span");
      text.textContent = u.file + ": " + u.text;
      li.appendChild(text);
      if (u.total && !u.stale) {
        var bar = document.createElement("progress");
        bar.max = Math.max(1, u.total);
        bar.value = u.done || 0;
        bar.setAttribute("aria-hidden", "true");  // the line says the same in words
        li.appendChild(document.createTextNode(" "));
        li.appendChild(bar);
      }
      list.appendChild(li);
    });
  }
  function poll() {
    if (!box.isConnected) return;
    fetch(box.dataset.paperProgress, { credentials: "same-origin", cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (d) {
        draw(d.uploads || []);
        if (!d.active) { finished.hidden = false; return; }
        setTimeout(poll, document.hidden ? 15000 : 4000);
      })
      .catch(function () {
        var li = document.createElement("li");
        li.textContent = box.dataset.error;
        list.textContent = "";
        list.appendChild(li);
        shown = "";
        setTimeout(poll, 15000);
      });
  }
  setTimeout(poll, 1500);
})();
