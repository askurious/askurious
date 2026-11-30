// Live vote, editing page (live/manage.html): drag a question or a page break by its handle to another place, also
// into another block (mouse and finger); saved with the editor's place_item (undo), then the page is loaded anew. After a
// save in the embedded item editor (it sends "live-item-saved") the list on the left is loaded anew.
(function () {
  var left = document.querySelector("[data-live-left]");
  if (!left) return;
  // a page in the editor frame that is not the embedded editor (after Rückgängig, the AI text check or a link):
  // it comes with its own header and footer, so it opens as the whole page instead of inside the column
  // the quiz box of a question saves by itself (control, action quiz_set); its title says what is set
  // (the same words as the bar of the other forms that save by themselves); Enter in a field saves, it does not
  // send the page
  document.querySelectorAll("[data-live-quiz]").forEach(function (quizForm) {
    var status = quizForm.querySelector("[data-live-quiz-status]");
    // the state goes to the head of the page (S2, saveState); the box's own line only shows a failure
    function say(text, kind) {
      status.textContent = text; status.className = "autosave-status flush is-" + kind;
      status.hidden = saveState(quizForm, kind, text, status) && kind !== "error";
    }
    status.hidden = saveState(quizForm, "idle", "", status);
    // one request at a time, as the shared autosave does: a change made while one is under way is sent after it,
    // with the form as it is then; two at once could arrive in the wrong order and keep the older state (F8)
    var saving = false, again = false;
    function send() {
      if (saving) { again = true; return; }
      saving = true;
      say(de_en("Speichert …", "Saving …"), "busy");
      fetch(quizForm.getAttribute("action"), { method: "POST", body: new FormData(quizForm), credentials: "same-origin", headers: { "X-Requested-With": "fetch" } })
        .then(function (r) {
          if (!r.ok) throw new Error(r.status);
          if (!again) say(de_en("Gespeichert " + saveClock(), "Saved " + saveClock()), "ok");
        })
        .catch(function () { say(de_en("Nicht gespeichert: keine Verbindung zum Server, oder die Anmeldung ist abgelaufen.",
                                       "Not saved: no connection to the server, or the sign-in has expired."), "error"); })
        .then(function () {
          saving = false;
          if (again) { again = false; send(); }
        });
    }
    quizForm.addEventListener("change", send);
    quizForm.addEventListener("submit", function (e) { e.preventDefault(); send(); });
  });
  var frame = document.querySelector("[data-live-editor]");
  if (frame) frame.addEventListener("load", function () {
    try {
      var url = new URL(frame.contentWindow.location.href);
      if (url.searchParams.get("embed") === "1") return;
      var item = url.pathname.match(/\/editor\/items\/(\d+)/);  // the full editor of a question: this page with it beside the list
      if (url.pathname === location.pathname) {  // this page itself (after Rückgängig): keep the question chosen, once;
        var last = 0;                            // a second time within seconds (the question is gone): without it
        try { last = +sessionStorage.getItem("live-frame-reload") || 0; sessionStorage.setItem("live-frame-reload", String(Date.now())); } catch (e) { /* no storage */ }
        if (Date.now() - last > 5000) location.reload(); else location.href = location.pathname;
      } else location.href = item ? location.pathname + "?item=" + item[1] : url.href;
    } catch (e) { /* another origin: leave it */ }
  });
  var token = document.querySelector("input[name=csrf_token]");
  var target = null, where = null;
  function clear() {
    document.querySelectorAll(".drop-before, .drop-after, .drop-into, .drop-onto").forEach(function (el) { el.classList.remove("drop-before", "drop-after", "drop-into", "drop-onto"); });
  }
  // a Leitfrage of an interview guide onto the middle half of another one (or of an Unterfrage of another one):
  // it becomes an Unterfrage there (data-onto, interview/guide.html); the outer quarters still place before or after
  function onto(row, dragged, y, box) {
    return dragged.hasAttribute("data-onto") && row.hasAttribute("data-onto") && row.dataset.ontoMain !== dragged.dataset.onto
      && y > box.top + box.height / 4 && y < box.bottom - box.height / 4;
  }
  function aim(x, y, dragged) {
    clear();
    var el = document.elementFromPoint(x, y);
    var row = el && el.closest("[data-live-row]");
    if (row && row !== dragged) {
      var box = row.getBoundingClientRect();
      if (onto(row, dragged, y, box)) {
        row.setAttribute("data-drop-label", de_en("als Unterfrage einfügen", "insert as a sub-question"));
        row.classList.add("drop-onto");
        target = row; where = "onto";
        return;
      }
      where = y < box.top + box.height / 2 ? "before" : "after";
      row.classList.add("drop-" + where);
      target = row;
      return;
    }
    var section = el && el.closest("[data-live-section]");
    if (section && !row) { section.classList.add("drop-into"); target = section; where = "into"; return; }
    target = null;
  }
  function drop(row) {
    if (!target) return;
    var section = target.closest("[data-live-section]");
    var others = Array.prototype.filter.call(section.querySelectorAll("[data-live-row]"), function (r) { return r !== row; });
    var pos = where === "into" ? others.length : others.indexOf(target) + (where === "after" ? 1 : 0);
    var body = new FormData();
    body.append("csrf_token", token ? token.value : "");
    body.append("block_id", section.dataset.liveSection);
    body.append("position", String(where === "onto" ? 0 : pos));
    if (where === "onto") body.append("onto", target.dataset.onto);
    fetch(row.dataset.place, { method: "POST", body: body, credentials: "same-origin" })
      .then(function (r) { if (r.ok) location.reload(); else actionFailed(r.status); })
      .catch(function () { actionFailed(0); });
  }
  // the shared dragging (pointerDrag): mouse, pen and finger, Escape or a cancelled pointer end without a drop.
  // A slide is taken anywhere on its row, not only at ⋮⋮ (a click without moving still opens it), and the slide
  // itself follows the pointer as a card (Ralf, 2026-10-16)
  pointerDrag({
    source: function (el) {
      var row = el.closest && !el.closest("button, input, select, textarea, form") && el.closest("[data-live-row]");
      return row && left.contains(row) ? { el: row } : null;
    },
    start: function (d) {
      target = null;
      d.ghost = d.el.cloneNode(true);
      d.ghost.removeAttribute("id");
      d.ghost.classList.add("live-item-ghost");
      d.ghost.style.width = d.el.getBoundingClientRect().width + "px";
      d.el.classList.add("is-dragging");
    },
    move: function (d) { aim(d.x, d.y, d.el); },
    drop: function (d) { var row = d.el; clear(); drop(row); },
    end: function (d) { d.el.classList.remove("is-dragging"); clear(); },
  });
  window.addEventListener("message", function (e) {
    if (e.origin !== location.origin || e.data !== "live-item-saved") return;
    fetch(location.href, { credentials: "same-origin" }).then(function (r) { return r.text(); }).then(function (html) {
      var fresh = new DOMParser().parseFromString(html, "text/html").querySelector("[data-live-left]");
      if (fresh) left.innerHTML = fresh.innerHTML;  // its data-submit-on-change selects work on (on the document)
    }).catch(function () { /* the old list stays until the page loads again */ });
  });
})();
