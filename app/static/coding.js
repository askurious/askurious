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

// The order of the own categories (Drag-and-drop concept, E2 and E3): the handle ⋮⋮ drags a category (mouse and pen
// at once, a finger on the handle as well); onto the upper or lower edge of another one it is reordered, onto its
// middle a dialog asks whether to merge the two (the form "Zusammenlegen" below does it). Alt+↑ and Alt+↓ on the handle
// move it one place. The order saves at once (codes stay; keys 1 to 9, results and export follow), and the message
// offers "Rückgängig". "Sonstiges" and "nicht verwertbar" stay last.
(function () {
  var list = document.querySelector("[data-coding-order]");
  if (!list) return;
  var url = list.getAttribute("data-coding-order"), mergeForm = document.querySelector("[data-coding-merge]");
  function items() { return Array.prototype.slice.call(list.querySelectorAll("[data-coding-cat]")); }
  function own() { return items().filter(function (li) { return !li.hasAttribute("data-fixed"); }); }
  function ids() { return items().map(function (li) { return li.getAttribute("data-coding-cat"); }); }
  function firstFixed() { return list.querySelector("[data-coding-cat][data-fixed]"); }

  // the numbers 1 to 9 at the categories and the ticks of every answer, in the new order
  function renumber() {
    var order = ids();
    items().forEach(function (li, i) { li.querySelector(".coding-key").textContent = i < 9 ? String(i + 1) : ""; });
    document.querySelectorAll(".coding-chips").forEach(function (chips) {
      var labels = {}, rest = null;
      chips.querySelectorAll("label.coding-chip").forEach(function (l) {
        var input = l.querySelector("input[name=cat]");
        if (input && input.value) labels[input.value] = l;
        else if (!rest) rest = l;
      });
      order.forEach(function (id, i) {
        var l = labels[id];
        if (!l) return;
        chips.insertBefore(l, rest || chips.querySelector("noscript"));
        var span = l.querySelector("span"), kbd = span.querySelector("kbd");
        if (i < 9) {
          if (!kbd) {
            kbd = document.createElement("kbd");
            span.insertBefore(document.createTextNode(" "), span.firstChild);
            span.insertBefore(kbd, span.firstChild);
          }
          kbd.textContent = String(i + 1);
        } else if (kbd) {
          if (kbd.nextSibling && kbd.nextSibling.nodeType === 3) kbd.nextSibling.remove();
          kbd.remove();
        }
      });
    });
  }
  function apply(order) {
    var at = firstFixed();
    order.forEach(function (id) {
      var li = list.querySelector('[data-coding-cat="' + id + '"]');
      if (li && !li.hasAttribute("data-fixed")) list.insertBefore(li, at);
    });
    renumber();
  }

  function post(target, data) {
    var body = new FormData();
    body.append("csrf_token", csrfToken());
    Object.keys(data).forEach(function (k) { [].concat(data[k]).forEach(function (v) { body.append(k, v); }); });
    return fetch(target, { method: "POST", body: body, credentials: "same-origin", headers: { "Accept": "application/json" } })
      .then(function (r) { return r.json().catch(function () { return { status: "error" }; }); },
            function () { return { status: "error", message: de_en("Nicht gespeichert: Verbindung unterbrochen.", "Not saved: the connection broke off.") }; });
  }
  function base() { var b = document.querySelector("input[name=base][data-guard-key=coding]"); return b ? b.value : ""; }

  function save(before) {
    var now = own().map(function (li) { return li.getAttribute("data-coding-cat"); });
    if (now.join() === before.join()) return;
    post(url, { ids: now, base: base() }).then(function (d) {
      if (d.status !== "saved") {
        apply(before);
        pageError(d.message || de_en("Nicht gespeichert", "Not saved"));
        if (d.status === "conflict") setTimeout(function () { location.reload(); }, 1500);
        return;
      }
      document.querySelectorAll("input[name=base][data-guard-key=coding]").forEach(function (b) { b.value = d.base; });
      var text = flash(d.message, "success");
      if (!text || !d.undo) return;
      var undo = document.createElement("button");
      undo.type = "button";
      undo.className = "button button-small button-secondary";
      undo.textContent = de_en("Rückgängig", "Undo");
      undo.addEventListener("click", function () {
        undo.disabled = true;
        post(d.undo, {}).then(function (u) {
          if (u.status !== "saved") { pageError(u.message || de_en("Nicht zurückgenommen.", "Not undone.")); return; }
          location.reload();
        });
      });
      text.appendChild(document.createTextNode(" "));
      text.appendChild(undo);
    });
  }

  // the keyboard: Alt+↑ and Alt+↓ on the handle
  list.addEventListener("keydown", function (e) {
    var handle = e.target.closest && e.target.closest("[data-coding-grab]");
    if (!handle || !e.altKey || (e.key !== "ArrowUp" && e.key !== "ArrowDown")) return;
    e.preventDefault();
    var li = handle.closest("[data-coding-cat]"), mine = own(), at = mine.indexOf(li), before = ids();
    if (e.key === "ArrowUp" && at > 0) list.insertBefore(li, mine[at - 1]);
    else if (e.key === "ArrowDown" && at < mine.length - 1) list.insertBefore(li, mine[at + 1].nextSibling);
    else return;
    renumber();
    handle.focus();
    save(before.filter(function (id) { return !list.querySelector('[data-coding-cat="' + id + '"][data-fixed]'); }));
  });

  // dragging
  function clear() {
    list.querySelectorAll(".is-before, .is-after, .is-drop").forEach(function (el) { el.classList.remove("is-before", "is-after", "is-drop"); });
  }
  pointerDrag({
    source: function (el) {
      var handle = el.closest && el.closest("[data-coding-grab]");
      return handle && list.contains(handle) ? { li: handle.closest("[data-coding-cat]") } : null;
    },
    start: function (d) {
      d.before = own().map(function (li) { return li.getAttribute("data-coding-cat"); });
      d.li.classList.add("is-dragged");
      d.ghost = document.createElement("div");
      d.ghost.className = "coding-ghost";
      d.ghost.textContent = d.li.getAttribute("data-name");
    },
    move: function (d) {
      clear();
      d.over = null;
      var under = document.elementFromPoint(d.x, d.y), li = under && under.closest("[data-coding-cat]");
      if (!li || li === d.li || !list.contains(li)) return;
      var box = li.getBoundingClientRect(), rel = (d.y - box.top) / box.height, fixed = li.hasAttribute("data-fixed");
      var how = rel < 0.25 ? "before" : rel > 0.75 ? "after" : "merge";
      if (fixed && !(how === "before" && li === firstFixed())) how = "merge";  // the two fixed ones stay last
      d.over = { li: li, how: how };
      li.classList.add(how === "merge" ? "is-drop" : "is-" + how);
    },
    drop: function (d) {
      var over = d.over;
      if (!over) return;
      if (over.how === "merge") {
        var a = d.li.getAttribute("data-name"), b = over.li.getAttribute("data-name");
        window.askConfirm({ title: de_en("Kategorien zusammenlegen?", "Merge the categories?"),
                            note: de_en("Alle Antworten von „{a}“ bekommen „{b}“; „{a}“ verschwindet. Rückgängig ist danach möglich.",
                                        "Every answer of “{a}” gets “{b}”; “{a}” disappears. It can be undone afterwards.").replace(/\{a\}/g, a).replace(/\{b\}/g, b),
                            ok: de_en("Zusammenlegen", "Merge") }).then(function (yes) {
          if (!yes || !mergeForm) return;
          mergeForm.elements.source.value = d.li.getAttribute("data-coding-cat");
          mergeForm.elements.target.value = over.li.getAttribute("data-coding-cat");
          mergeForm.submit();
        });
        return;
      }
      list.insertBefore(d.li, over.how === "before" ? over.li : over.li.nextSibling);
      renumber();
      save(d.before);
    },
    end: function (d) { d.li.classList.remove("is-dragged"); clear(); },
  });
})();
