// "Stellen je Kategorie" (templates/transcript_coding/passages.html, Drag-and-drop concept E5): "Andere Kategorie …"
// at a passage opens the category tree (tc_picker.js); a choice moves the passage to that category through the same
// route as in the coding view (view_page.recode_passage), asks first when it was an anchor or a further example, and
// offers "Rückgängig" in the message. No dragging on this page.
(function () {
  var dialog = document.querySelector("[data-tc-recode-dialog]");
  if (!dialog) return;
  var select = dialog.querySelector("select[data-tc-pick]"), quote = dialog.querySelector("[data-tc-recode-quote]");
  var current = null;  // the button of the passage being moved

  function post(url, body) {
    return fetch(url, { method: "POST", credentials: "same-origin",
                        headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken(), "X-Requested-With": "fetch" },
                        body: JSON.stringify(body || {}) })
      .then(function (r) { return r.json().catch(function () { return { ok: false }; }); },
            function () {
              return { ok: false, error: de_en("Nicht gespeichert: Verbindung unterbrochen. Bitte erneut versuchen.",
                                               "Not saved: the connection broke off. Please try again.") };
            });
  }
  function nameOf(id) {
    var o = select.querySelector('option[value="' + id + '"]');
    return o ? (o.getAttribute("data-path") || o.textContent) : "";
  }

  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-tc-recode]");
    if (!b) return;
    current = b;
    var item = b.closest("[data-tc-passage]"), text = item ? item.querySelector("p") : null;
    quote.textContent = text ? text.textContent : "";
    Array.prototype.forEach.call(select.options, function (o) { o.disabled = o.value === b.getAttribute("data-cat"); });
    select.value = "";
    var picker = window.tcPicker(select);
    if (dialog.showModal && !dialog.open) dialog.showModal();
    picker.search.value = "";
    picker.draw();
    picker.search.focus();
  });

  select.addEventListener("change", function () {
    if (!current || !select.value) return;
    var b = current, to = select.value;
    dialog.close();
    move(b, to, false);
  });

  function move(b, to, sure) {
    b.disabled = true;
    post(b.getAttribute("data-tc-recode"), { cat: Number(to), sure: sure ? 1 : "" }).then(function (d) {
      b.disabled = false;
      if (d.ask) {
        window.askConfirm({ title: de_en("Stelle verschieben?", "Move the passage?"), note: d.ask, ok: de_en("Verschieben", "Move") })
          .then(function (yes) { if (yes) move(b, to, true); });
        return;
      }
      if (!d.ok) { flash(d.error || de_en("Nicht verschoben.", "Not moved."), "error"); return; }
      var item = b.closest("[data-tc-passage]"), from = b.getAttribute("data-cat");
      if (item) item.hidden = true;  // it no longer belongs to the category shown
      var text = flash(de_en("Verschoben nach „{name}“.", "Moved to “{name}”.").replace("{name}", nameOf(to)), "success");
      if (!text) return;
      var undo = document.createElement("button");
      undo.type = "button";
      undo.className = "button button-small button-secondary";
      undo.textContent = de_en("Rückgängig", "Undo");
      undo.addEventListener("click", function () {
        undo.disabled = true;
        post(d.undo_url).then(function (u) {
          if (!u.ok) { flash(u.error || de_en("Nicht zurückgenommen.", "Not undone."), "error"); return; }
          b.setAttribute("data-cat", from);
          if (item) item.hidden = false;
          text.textContent = de_en("Zurückgenommen.", "Taken back.");
          undo.remove();
        });
      });
      text.appendChild(document.createTextNode(" "));
      text.appendChild(undo);
    });
  }
})();
