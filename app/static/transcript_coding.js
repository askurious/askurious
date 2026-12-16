// An analysis of interview transcripts (app/transcript_coding/base.py, templates/transcript_coding/project.html): the
// buttons "Hauptkategorie", "Kandidat vorschlagen" and "Unterkategorie" open one dialog; while the name is typed, the
// categories with a similar name show first, and once they were shown the button says "Trotzdem neu anlegen".
// The dialog of a new analysis (index.html): the Themenblöcke only for "dem Leitfaden".
// "Einordnen nach …" of a new category (both dialogs, also transcript_coding_code.js): "am Anfang", after each of the
// categories of the chosen level, "am Ende". `preset` (the id of the category the dialog was opened from) chooses
// "directly after it"; otherwise the end.
window.tcAfterOptions = function (select, rows, preset) {
  if (!select) return;
  select.textContent = "";
  function add(value, text) {
    var o = document.createElement("option");
    o.value = value;
    o.textContent = text;
    select.appendChild(o);
  }
  if (rows.length) add("start", de_en("am Anfang", "at the start"));
  rows.forEach(function (r, i) {
    if (i < rows.length - 1) add(String(r[0]), de_en("nach „", "after “") + r[1] + de_en("“", "”"));
  });
  add("", de_en("am Ende", "at the end"));
  var last = rows.length ? String(rows[rows.length - 1][0]) : "";
  select.value = preset && String(preset) !== last && rows.some(function (r) { return String(r[0]) === String(preset); }) ? String(preset) : "";
  select.closest("label").hidden = !rows.length;  // nothing there yet: it simply comes first
};

// "Einordnen" in the fold "Bearbeiten" of a category (Drag-and-drop concept, E1): the same choices as for a new
// category, without the category itself; chosen is its place now ("am Anfang", after the one before it, "am Ende").
// The form posts to the route of dragging between siblings, so "Rückgängig" takes it back the same way.
(function () {
  function fillOrder() {
    var el = document.getElementById("tc-siblings"), lists = {};
    try { lists = el ? JSON.parse(el.textContent) : {}; } catch (e) { /* no lists: the forms stay hidden */ }
    document.querySelectorAll("form[data-tc-order]").forEach(function (f) {
      var id = f.getAttribute("data-tc-order"), all = lists[f.getAttribute("data-tc-order-of")] || [];
      var at = all.findIndex(function (r) { return String(r[0]) === id; });
      var rest = all.filter(function (r) { return String(r[0]) !== id; });
      var select = f.querySelector("[data-tc-order-after]");
      window.tcAfterOptions(select, rest, null);
      if (at > 0) select.value = at === all.length - 1 ? "" : String(all[at - 1][0]);
      else if (rest.length) select.value = "start";
      f.hidden = at < 0 || !rest.length;  // alone on its level: nothing to reorder
    });
  }
  fillOrder();
  document.addEventListener("tc:redrawn", fillOrder);
})();

(function () {
  var projectForm = document.querySelector("[data-tc-new-project]");
  if (projectForm) {
    var blocks = projectForm.querySelector("[data-tc-blocks]");
    var sync = function () {
      var start = projectForm.querySelector("[data-tc-start]:checked");
      if (blocks) blocks.hidden = !start || start.value !== "guide";
      var file = projectForm.querySelector("[data-tc-qdc]");
      if (file) {
        file.hidden = !start || start.value !== "qdc";
        file.required = !file.hidden;
      }
    };
    projectForm.addEventListener("change", sync);
    sync();
  }

  // merging a blurring pair (overview.html): the direction chosen sets what goes into what
  document.addEventListener("change", function (e) {
    var radio = e.target.closest && e.target.closest("[data-tc-merge]");
    if (!radio) return;
    var parts = radio.getAttribute("data-tc-merge").split(":"), f = radio.form;
    f.elements.target.value = parts[0];
    f.elements.source.value = parts[1];
  });

  var form = document.querySelector("[data-tc-form]");
  if (!form) return;
  var dialog = form.closest("dialog");
  var name = form.querySelector("[data-tc-name]"), box = form.querySelector("[data-tc-similar]");
  var list = form.querySelector("[data-tc-similar-list]"), submit = form.querySelector("[data-tc-submit]");
  var anyway = form.querySelector("[data-tc-anyway]"), where = form.querySelector("[data-tc-where]");
  var timer = null, asked = 0, shown = false;
  // the categories of each level for "Einordnen nach …" (read anew: the page may have been redrawn meanwhile)
  function siblings() {
    var el = document.getElementById("tc-siblings");
    try { return el ? JSON.parse(el.textContent) : {}; } catch (e) { return {}; }
  }

  function reset() {
    shown = false;
    anyway.value = "";
    box.hidden = true;
    list.textContent = "";
    submit.textContent = de_en("Anlegen", "Create");
  }

  // the category system, list and map: drag a category (the handle ⋮⋮ in the list, the node on the map; with a finger
  // on the map after holding it a moment, so that the map still scrolls). Onto a category: a dialog asks "unter B
  // hängen" or "mit B zusammenführen und vereinheitlichen"; onto its upper or lower edge between siblings: reordered;
  // onto "als Hauptkategorie" (the list's zone, the map's root): a main category. The server checks everything.
  var area = document.querySelector("[data-tc-csrf]"), dropMain = document.querySelector("[data-tc-drop-main]");
  var info = document.getElementById("tc-drop-data"), data = info ? JSON.parse(info.textContent) : null;
  document.addEventListener("tc:redrawn", function () {  // the list was drawn anew in place (transcript_coding_live.js)
    area = document.querySelector("[data-tc-csrf]");
    dropMain = document.querySelector("[data-tc-drop-main]");
    try { data = info ? JSON.parse(info.textContent) : null; } catch (e) { /* the old data stays */ }
  });
  var dialogDrop = document.querySelector("[data-tc-drop-dialog]");
  var drag = null, hold = null;
  function catOf(id) { return data && data.cats[String(id)]; }
  function edgeOf(target, y) {  // "before", "after" (between siblings) or "on"
    var r = target.getBoundingClientRect(), edge = Math.min(10, r.height / 4);
    return y < r.top + edge ? "before" : y > r.bottom - edge ? "after" : "on";
  }
  function dropAt(x, y) {
    var el = document.elementFromPoint(x, y);
    var target = el && el.closest("[data-tc-drop-main], [data-tc-cat]");
    if (!target || target === drag.card) return null;
    if (target.hasAttribute("data-tc-drop-main")) return { el: target, how: "main" };
    var a = catOf(drag.id), b = catOf(target.getAttribute("data-tc-cat"));
    if (!a || !b) return null;
    var how = edgeOf(target, y);
    if (how !== "on" && (!window.tcDrop.siblings(a, b) || a.propose)) how = "on";  // reordering others': not as a proposal
    if (how === "on" && (b.anc || []).indexOf(a.id) >= 0) return null;  // not onto something below itself
    return { el: target, how: how };
  }
  function mark(over) {
    if (drag.over && drag.over.el) drag.over.el.classList.remove("is-drop", "is-before", "is-after");
    if (over) over.el.classList.add(over.how === "before" ? "is-before" : over.how === "after" ? "is-after" : "is-drop");
    drag.over = over;
  }
  function start() {
    drag.moved = true;
    drag.card.classList.add("is-dragged");
    document.body.classList.add("tc-dragging");
    if (dropMain && dropMain.tagName !== "g") dropMain.hidden = false;
    document.querySelectorAll("[data-tc-cat]").forEach(function (el) {  // where it cannot go: greyed
      var c = catOf(el.getAttribute("data-tc-cat"));
      if (c && el !== drag.card && (c.anc || []).indexOf(Number(drag.id)) >= 0) el.classList.add("is-off");
    });
  }
  function post(url, fields) {
    var body = new FormData();
    body.append("csrf_token", area.getAttribute("data-tc-csrf"));
    body.append("json", "1");
    Object.keys(fields).forEach(function (k) { body.append(k, fields[k]); });
    return fetch(url, { method: "POST", body: body, credentials: "same-origin" })
      .then(function () { location.reload(); }, function () { location.reload(); });  // the page says what happened
  }
  document.addEventListener("pointerdown", function (e) {
    var handle = e.target.closest && e.target.closest("[data-tc-grab]");
    if (!handle || !area || e.button > 0) return;
    drag = { id: handle.getAttribute("data-tc-grab"), url: handle.getAttribute("data-tc-move-url"),
             card: handle.closest("[data-tc-cat]"), x: e.clientX, y: e.clientY, moved: false, over: null, pointer: e.pointerId };
    if (e.pointerType === "touch" && handle.tagName === "g") {  // the map: hold a moment, else it scrolls
      hold = setTimeout(function () { if (drag && !drag.moved) { start(); if (navigator.vibrate) navigator.vibrate(10); } }, 400);
      return;
    }
    e.preventDefault();
    try { handle.setPointerCapture(e.pointerId); } catch (err) { /* an SVG element in an old browser */ }
  });
  document.addEventListener("touchmove", function (e) { if (drag && drag.moved) e.preventDefault(); }, { passive: false });
  document.addEventListener("pointermove", function (e) {
    if (!drag) return;
    if (!drag.moved) {
      if (Math.abs(e.clientX - drag.x) + Math.abs(e.clientY - drag.y) < 6) return;
      if (hold) { clearTimeout(hold); hold = null; drag = null; return; }  // a finger that scrolls the map
      start();
    }
    var over = dropAt(e.clientX, e.clientY);
    if (!over || !drag.over || over.el !== drag.over.el || over.how !== drag.over.how) mark(over);
  });
  function end(send) {
    if (hold) { clearTimeout(hold); hold = null; }
    if (!drag) return;
    var d = drag;
    drag = null;
    if (d.moved) window.tcDraggedAt = Date.now();  // the click that follows a drag opens no dialog
    d.card.classList.remove("is-dragged");
    document.body.classList.remove("tc-dragging");
    document.querySelectorAll(".is-off").forEach(function (el) { el.classList.remove("is-off"); });
    if (dropMain && dropMain.tagName !== "g") dropMain.hidden = true;
    var over = d.over;
    if (over) over.el.classList.remove("is-drop", "is-before", "is-after");
    if (!send || !d.moved || !over) return;
    if (over.how === "main") { post(d.url, { parent: "" }); return; }
    var b = over.el.getAttribute("data-tc-cat");
    if (over.how === "before" || over.how === "after") {
      var next = over.how === "before" ? b : nextSibling(d.id, b);
      post(d.url.replace(/\/move$/, "/order"), { before: next || "" });
      return;
    }
    openDrop(d.id, b, d.url);
  }
  function nextSibling(id, b) {  // the sibling after b (not the dragged one), for "after b"
    var a = catOf(id), list = Object.keys(data.cats).map(function (k) { return data.cats[k]; })
      .filter(function (c) { return window.tcDrop.siblings(a, c) || c.id === a.id; });
    var nodes = Array.prototype.map.call(document.querySelectorAll("[data-tc-cat]"), function (el) { return Number(el.getAttribute("data-tc-cat")); });
    list.sort(function (x, y) { return nodes.indexOf(x.id) - nodes.indexOf(y.id); });
    var rest = list.filter(function (c) { return c.id !== a.id; }).map(function (c) { return c.id; });
    var at = rest.indexOf(Number(b));
    return at >= 0 && at + 1 < rest.length ? rest[at + 1] : "";
  }
  document.addEventListener("pointerup", function () { end(true); });
  document.addEventListener("pointercancel", function () { end(false); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") end(false); });

  // the dialog after a drop onto a category: both side by side, "unter B hängen", or merge and harmonise; without
  // `moveUrl` (from "Zusammenführen mit …", a blurring pair) only merging
  function openDrop(aid, bid, moveUrl) {
    var a = catOf(aid), b = catOf(bid);
    if (!dialogDrop || !a || !b) return;
    var f = dialogDrop.querySelector("[data-tc-drop-merge]"), hangForm = dialogDrop.querySelector("[data-tc-drop-hang]");
    dialogDrop.querySelector("[data-tc-drop-title]").textContent = (moveUrl ? de_en("„{a}“ auf „{b}“ abgelegt", "“{a}” dropped onto “{b}”")
      : de_en("„{a}“ und „{b}“", "“{a}” and “{b}”")).replace("{a}", a.name).replace("{b}", b.name);
    hangForm.hidden = !moveUrl;
    [["a", a], ["b", b]].forEach(function (pair) {
      var box = dialogDrop.querySelector("[data-tc-drop-" + pair[0] + "]");
      box.querySelector("[data-f=name]").textContent = pair[1].name;
      box.querySelector("[data-f=definition]").textContent = pair[1].definition || "–";
      box.querySelector("[data-f=delimitation]").textContent = pair[1].delimitation || "–";
      box.querySelector("[data-f=anchor]").textContent = pair[1].anchor ? "„" + pair[1].anchor + "“" : "–";
      box.querySelector("[data-f=n]").textContent = pair[1].n;
    });
    var h = window.tcDrop.hang(data, a, b), m = window.tcDrop.merge(data, a, b);
    hangForm.action = moveUrl || "";
    hangForm.elements.parent.value = b.id;
    hangForm.querySelector("button").textContent = (h.propose ? de_en("Unter „{b}“ hängen vorschlagen", "Propose to put under “{b}”")
                                                    : de_en("Unter „{b}“ hängen", "Put under “{b}”")).replace("{b}", b.name);
    hangForm.querySelector("button").disabled = !h.ok || !moveUrl;
    hangForm.querySelector("[data-why]").textContent = h.why;
    f.elements.source.value = a.id;
    f.elements.target.value = b.id;
    f.elements.back.value = location.pathname + location.search;
    f.elements.name.value = b.name;
    f.elements.definition.value = b.definition || "";
    f.elements.delimitation.value = b.delimitation || "";
    f.querySelector("input[name=anchor][value=target]").checked = true;
    f.querySelector("input[name=anchor][value=source]").disabled = !a.anchor;
    f.querySelectorAll("[data-take]").forEach(function (btn) { btn.setAttribute("data-from", a.id); });
    f.querySelector("[data-tc-drop-merge-title]").textContent = (m.propose ? de_en("Vorschlag: mit „{b}“ zusammenführen und vereinheitlichen", "Proposal: merge with “{b}” and harmonise")
                                                                  : de_en("Mit „{b}“ zusammenführen und vereinheitlichen", "Merge with “{b}” and harmonise")).replace("{b}", b.name);
    var mergeButton = f.querySelector("button:not([type=button])");
    if (mergeButton) mergeButton.textContent = m.propose ? de_en("Vorschlag senden", "Send proposal") : de_en("Zusammenführen", "Merge");
    f.querySelectorAll("input, textarea, button").forEach(function (el) { if (!el.hasAttribute("data-keep")) el.disabled = !m.ok; });
    f.querySelector("[data-why]").textContent = m.why;
    if (!a.anchor) f.querySelector("input[name=anchor][value=source]").disabled = true;
    if (dialogDrop.showModal && !dialogDrop.open) dialogDrop.showModal();
  }
  if (dialogDrop) {
    dialogDrop.addEventListener("click", function (e) {  // the buttons to take a field over: the field as the dragged one has it
      var btn = e.target.closest("[data-take]");
      if (!btn) return;
      var a = catOf(btn.getAttribute("data-from")), field = btn.getAttribute("data-take");
      dialogDrop.querySelector("[data-tc-drop-merge]").elements[field].value = a[field] || "";
    });
    var wanted = /[?&]merge=(\d+),(\d+)/.exec(location.search);  // from merging a blurring pair on the overview
    if (wanted && data) openDrop(wanted[1], wanted[2], "");
    // "Zusammenführen mit …" at a category of the list
    document.addEventListener("submit", function (e) {
      var f = e.target.closest("[data-tc-merge-with]"), target = f && f.querySelector("select").value;
      if (target) openDrop(f.getAttribute("data-tc-merge-with"), target, "");
    });
  }

  // a step without a reload: the answer of the server as a message, with "Rückgängig" where `undo` (a function) is given
  function ask(url, fields) {
    var body = new FormData();
    body.append("csrf_token", area.getAttribute("data-tc-csrf"));
    body.append("json", "1");
    Object.keys(fields).forEach(function (k) { body.append(k, fields[k]); });
    return fetch(url, { method: "POST", body: body, credentials: "same-origin", headers: { "X-Requested-With": "fetch" } })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); });
  }
  function failed() { flash(de_en("Nicht gespeichert. Bitte die Seite neu laden.", "Not saved. Please reload the page."), "error"); }
  function say(d, undo) {
    document.querySelectorAll("[data-tc-said]").forEach(function (n) { n.remove(); });  // only the last step can be taken back
    var text = flash(d.message || d.error, d.ok ? "success" : "error");
    if (!text) return;
    text.parentNode.setAttribute("data-tc-said", "");
    if (!d.ok || !undo) return;
    var b = document.createElement("button");
    b.type = "button";
    b.className = "button button-small button-secondary flash-undo";
    b.textContent = de_en("Rückgängig", "Undo");
    b.addEventListener("click", function () { b.disabled = true; undo(); });
    text.after(b);
  }
  function refresh() { return window.tcLiveRefresh ? window.tcLiveRefresh() : Promise.resolve(false); }
  function takenBack(d) { say(d); if (d.ok) refresh(); }

  // removing a category: at once, the row goes and the page stays where it is; with passages a dialog asks first
  var removeDialog = document.querySelector("[data-tc-remove-dialog]"), removing = null;
  function gone(id, d, undo) {
    if (removeDialog && removeDialog.open) removeDialog.close();
    say(d, undo);
    if (!d.ok) return;
    var card = document.getElementById("k" + id), row = card && (card.closest(".tc-level") || (card.matches(".tc-main") ? card.closest(".tc-branch") : card));
    if (d.removed && row) row.remove();
    refresh().then(function () {  // the focus goes on beside the category that is gone
      var next = d.removed && d.beside && document.querySelector("#k" + d.beside + " [data-tc-remove] button, #k" + d.beside + " summary");
      if (next) next.focus({ preventScroll: true });
    });
  }
  function removed(id, d) {
    var undo = document.querySelector("[data-tc-undo-url]");
    gone(id, d, d.removed && d.step && undo ? function () {
      ask(undo.getAttribute("data-tc-undo-url"), { step: d.step }).then(takenBack, failed);
    } : null);
  }
  function askRemove(form, why) {
    removing = { id: form.getAttribute("data-tc-remove"), url: form.action };
    var into = removeDialog.querySelector("[data-tc-remove-into]"), sel = into.querySelector("[data-tc-remove-target]");
    var fresh = sel.cloneNode(false), old = sel.parentNode.querySelector(".tc-pick");  // the targets of this category
    fresh.className = "";
    fresh.removeAttribute("tabindex");
    fresh.removeAttribute("aria-hidden");
    if (old) old.remove();
    fresh.setAttribute("data-tc-merge-of", removing.id);
    sel.replaceWith(fresh);
    if (window.tcPicker) window.tcPicker(fresh);
    into.hidden = !fresh.options.length;
    removeDialog.querySelector("[data-tc-remove-text]").textContent = why.text;
    removeDialog.querySelector("[data-tc-remove-all]").hidden = !why.may;
    removeDialog.querySelector("[data-tc-remove-propose]").hidden = why.may || why.open;
    removeDialog.querySelector("[data-tc-remove-open]").hidden = why.may || !why.open;
    removeDialog.querySelector("[name=reason]").value = "";
    if (removeDialog.showModal && !removeDialog.open) removeDialog.showModal();
  }
  document.addEventListener("submit", function (e) {
    var f = e.target.closest("[data-tc-remove]");
    if (!f || !removeDialog || !area || !window.fetch) return;
    e.preventDefault();
    ask(f.action, {}).then(function (d) {
      if (d.ask) askRemove(f, d.ask);
      else removed(f.getAttribute("data-tc-remove"), d);
    }, failed);
  });
  if (removeDialog) removeDialog.addEventListener("submit", function (e) {
    var f = e.target, mine = removing;
    if (!mine) return;
    e.preventDefault();
    if (f.matches("[data-tc-remove-into]")) {
      ask(f.getAttribute("data-url"), { source: mine.id, target: f.querySelector("select").value }).then(function (d) { gone(mine.id, d); }, failed);
    } else {
      ask(mine.url, f.matches("[data-tc-remove-propose]") ? { propose: "1", reason: f.elements.reason.value } : { passages: "1" })
        .then(function (d) { removed(mine.id, d); }, failed);
    }
  });

  // the diagram: a click on a dashed line (or Enter) says why the two blur and offers what to do; "Passt so" hides it
  var pairDialog = document.querySelector("[data-tc-pair-dialog]"), pair = null;
  function openPair(line) {
    var ids = line.getAttribute("data-tc-pair").split(",");
    pair = { a: ids[0], b: ids[1] };
    var an = line.getAttribute("data-a-name"), bn = line.getAttribute("data-b-name");
    pairDialog.querySelector("#tc-pair-title").textContent = de_en("„{a}“ und „{b}“", "“{a}” and “{b}”").replace("{a}", an).replace("{b}", bn);
    var why = pairDialog.querySelector("[data-tc-pair-why]");
    why.textContent = "";
    line.getAttribute("data-why").split("|").forEach(function (t) {
      var li = document.createElement("li");
      li.textContent = t;
      why.appendChild(li);
    });
    var passages = pairDialog.querySelector("[data-tc-pair-passages]"), delimit = pairDialog.querySelector("[data-tc-pair-delimit]");
    passages.href = passages.href.split("?")[0] + "?cat=" + pair.a + "&cat=" + pair.b;
    if (delimit) delimit.href = delimit.href.split("#")[0] + "#k" + pair.a;
    pairDialog.querySelectorAll("[data-tc-pair-merge]").forEach(function (b) {
      var ab = b.getAttribute("data-tc-pair-merge") === "ab", x = catOf(ab ? pair.a : pair.b), y = catOf(ab ? pair.b : pair.a);
      var m = x && y ? window.tcDrop.merge(data, x, y) : { ok: false, why: "" };
      b.textContent = de_en("„{a}“ in „{b}“ zusammenführen …", "Merge “{a}” into “{b}” …").replace("{a}", ab ? an : bn).replace("{b}", ab ? bn : an);
      b.disabled = !m.ok;
      b.title = m.why;
    });
    if (pairDialog.showModal && !pairDialog.open) pairDialog.showModal();
  }
  if (pairDialog) {
    document.addEventListener("click", function (e) {
      var line = e.target.closest && e.target.closest(".tc-map [data-tc-pair]");
      if (line && Date.now() - (window.tcDraggedAt || 0) >= 500) openPair(line);
    });
    document.addEventListener("keydown", function (e) {
      var line = e.target.closest && e.target.closest(".tc-map [data-tc-pair]");
      if (!line || (e.key !== "Enter" && e.key !== " ")) return;
      e.preventDefault();
      openPair(line);
    });
    pairDialog.addEventListener("click", function (e) {
      var b = e.target.closest("[data-tc-pair-merge]");
      if (!b) return;
      pairDialog.close();
      if (b.getAttribute("data-tc-pair-merge") === "ab") openDrop(pair.a, pair.b, "");
      else openDrop(pair.b, pair.a, "");
    });
    pairDialog.addEventListener("submit", function (e) {
      var f = e.target.closest("[data-tc-pair-ok]"), p = pair;
      if (!f) return;
      e.preventDefault();
      pairDialog.close();
      ask(f.getAttribute("data-url"), { a: p.a, b: p.b, ok: "1" }).then(function (d) {
        say(d, function () { ask(f.getAttribute("data-url"), { a: p.a, b: p.b, ok: "" }).then(takenBack, failed); });
        refresh();
      }, failed);
    });
  }

  // the list of the category system: fold what stands below a category (data-tc-anc names the ids above each one)
  document.addEventListener("click", function (e) {
    var fold = e.target.closest("[data-tc-fold]");
    if (!fold) return;
    var open = fold.getAttribute("aria-expanded") !== "false";
    fold.setAttribute("aria-expanded", open ? "false" : "true");
    fold.classList.toggle("is-folded", open);
    document.querySelectorAll('[data-tc-anc~="' + fold.getAttribute("data-tc-fold") + '"]').forEach(function (el) { el.hidden = open; });
  });

  // search by name or number, "Alle / Meine" and folding all (feedback 2026-11-06): a hit shows with the categories it
  // hangs under; the choice of "Meine" stays in this browser; drawn again after the part was swapped in place
  var tools = document.querySelector("[data-tc-list-tools]");
  if (tools) {
    var listSearch = tools.querySelector("[data-tc-list-search]"), none = tools.querySelector("[data-tc-list-none]");
    var pidMatch = /coding\/(\d+)/.exec(location.pathname), MINE = "tc-mine-" + (pidMatch ? pidMatch[1] : "");
    var mineOnly = false;
    try { mineOnly = JSON.parse(localStorage.getItem(MINE) || "false") === true; } catch (err) { mineOnly = false; }
    var hitOf = function (el, q) {
      if (!q) return true;
      if (/^\d+(\.\d*)*$/.test(q)) {
        var n = el.getAttribute("data-tc-num") || "", bare = q.replace(/\.$/, "");
        return n === bare || n.indexOf(bare + ".") === 0;
      }
      return (el.getAttribute("data-tc-name") || "").indexOf(q) >= 0;
    };
    var holder = function (el) { return el.closest(".tc-level") || el; };
    var filterList = function () {
      var q = listSearch.value.trim().toLowerCase(), filtered = !!q || mineOnly;
      var catsEls = Array.prototype.slice.call(document.querySelectorAll("#kategorien [data-tc-cat]"));
      var keep = {};
      catsEls.forEach(function (el) {
        if (!hitOf(el, q) || (mineOnly && !el.hasAttribute("data-tc-mine"))) return;
        keep[el.getAttribute("data-tc-cat")] = "hit";
        (el.getAttribute("data-tc-anc-of") || "").split(" ").forEach(function (a) { if (a && !keep[a]) keep[a] = "context"; });
      });
      var any = false;
      catsEls.forEach(function (el) {
        var k = keep[el.getAttribute("data-tc-cat")];
        el.classList.toggle("is-context", filtered && k === "context");
        if (!filtered) return;
        holder(el).hidden = !k;
        if (k) any = true;
      });
      document.querySelectorAll("#kategorien .tc-branch").forEach(function (b) {
        var main = b.querySelector(".tc-main");
        if (filtered) b.hidden = !keep[main.getAttribute("data-tc-cat")];
        else b.hidden = false;
      });
      if (!filtered) {  // back to the folds as they were
        catsEls.forEach(function (el) { holder(el).hidden = false; });
        document.querySelectorAll('#kategorien [data-tc-fold][aria-expanded="false"]').forEach(function (f) {
          document.querySelectorAll('[data-tc-anc~="' + f.getAttribute("data-tc-fold") + '"]').forEach(function (el) { el.hidden = true; });
        });
      }
      document.querySelectorAll("#kategorien [data-tc-new]").forEach(function (b) { if (b.closest(".tc-subs") && b.parentNode.classList.contains("tc-subs")) b.hidden = filtered; });
      none.hidden = !filtered || any;
    };
    listSearch.addEventListener("input", filterList);
    tools.querySelectorAll("[data-tc-list-mine]").forEach(function (b) {
      b.setAttribute("aria-pressed", (b.getAttribute("data-tc-list-mine") === "1") === mineOnly ? "true" : "false");
      b.addEventListener("click", function () {
        mineOnly = b.getAttribute("data-tc-list-mine") === "1";
        try { localStorage.setItem(MINE, JSON.stringify(mineOnly)); } catch (err) { /* only a convenience */ }
        tools.querySelectorAll("[data-tc-list-mine]").forEach(function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); });
        filterList();
      });
    });
    tools.querySelectorAll("[data-tc-fold-all]").forEach(function (b) {
      b.addEventListener("click", function () {
        var fold = b.getAttribute("data-tc-fold-all") === "1";
        document.querySelectorAll("#kategorien [data-tc-fold]").forEach(function (f) {
          f.setAttribute("aria-expanded", fold ? "false" : "true");
          f.classList.toggle("is-folded", fold);
          document.querySelectorAll('[data-tc-anc~="' + f.getAttribute("data-tc-fold") + '"]').forEach(function (el) { el.hidden = fold; });
        });
        if (listSearch.value || mineOnly) filterList();
      });
    });
    document.addEventListener("tc:redrawn", filterList);
    filterList();
  }

  document.addEventListener("click", function (e) {
    var opener = e.target.closest("[data-tc-new]");
    if (!opener || !dialog) return;
    var kind = opener.getAttribute("data-kind");
    form.querySelector("[data-tc-kind]").value = kind;
    form.querySelector("[data-tc-parent]").value = opener.getAttribute("data-parent") || "";
    where.textContent = kind === "sub" ? de_en("Unterkategorie unter „", "Subcategory under “") + opener.getAttribute("data-parent-name") + de_en("“", "”")
      : kind === "candidate" ? de_en("Kandidat für eine neue Hauptkategorie: Die Forschenden entscheiden, ob er eine wird.", "Candidate for a new main category: the researchers decide whether it becomes one.")
      : de_en("Neue Hauptkategorie", "New main category");
    var parentId = opener.getAttribute("data-parent") || "";
    window.tcAfterOptions(form.querySelector("[data-tc-after]"), siblings()[kind === "sub" ? parentId : kind] || [],
                          opener.getAttribute("data-after"));
    form.querySelectorAll("input[name=name], textarea").forEach(function (el) { el.value = ""; });
    reset();
    if (dialog.showModal && !dialog.open) dialog.showModal();
    name.focus();
  });

  function show(rows) {
    list.textContent = "";
    rows.forEach(function (r) {
      var li = document.createElement("li");
      var head = document.createElement("strong");
      head.textContent = r.name;
      li.appendChild(head);
      var meta = [];
      if (r.parent) meta.push(de_en("unter ", "under ") + r.parent);
      if (r.kind === "candidate") meta.push(de_en("Kandidat", "candidate"));
      if (r.author) meta.push(de_en("von ", "by ") + r.author);
      if (r.former && r.former.length) meta.push(de_en("früher: ", "formerly: ") + r.former.join(", "));
      if (meta.length) { var m = document.createElement("span"); m.className = "muted small"; m.textContent = meta.join(" · "); li.appendChild(m); }
      if (r.definition) { var d = document.createElement("div"); d.className = "small"; d.textContent = r.definition; li.appendChild(d); }
      var take = document.createElement("a");
      take.href = "#k" + r.id;
      take.className = "button button-small button-secondary";
      take.textContent = de_en("Diese nehmen", "Use this one");
      take.addEventListener("click", function () { if (dialog.open) dialog.close(); });
      li.appendChild(take);
      list.appendChild(li);
    });
    box.hidden = !rows.length;
    shown = rows.length > 0;
    submit.textContent = shown ? de_en("Trotzdem neu anlegen", "Create anyway") : de_en("Anlegen", "Create");
  }

  name.addEventListener("input", function () {
    clearTimeout(timer);
    timer = setTimeout(function () {
      var mine = ++asked, q = name.value.trim();
      if (q.length < 2) { show([]); return; }
      fetch(form.getAttribute("data-similar-url") + "?q=" + encodeURIComponent(q), { credentials: "same-origin", headers: { "X-Requested-With": "fetch" } })
        .then(function (r) { return r.ok ? r.json() : []; })
        .then(function (rows) { if (mine === asked) show(rows || []); })
        .catch(function () { /* the server checks again when the form is sent */ });
    }, 250);
  });

  form.addEventListener("submit", function () {
    if (shown) anyway.value = "1";  // the similar ones were shown: the person chose to create a new one
  });
})();

// "Zwei andere Kategorien zusammenführen …" on the overview: a dialog with two category pickers (tc_picker.js); "Weiter"
// opens the dialog of the category system that merges and harmonises (?merge=a,b), as for a blurring pair
(function () {
  var dialog = document.querySelector("[data-tc-merge-dialog]");
  var opener = document.querySelector("[data-tc-merge-open]");
  if (!dialog || !opener) return;
  var form = dialog.querySelector("[data-tc-merge-pick]"), what = dialog.querySelector("[data-tc-merge-what]");
  var source = form.elements.source, target = form.elements.target;
  function label(sel) {
    var o = sel.options[sel.selectedIndex];
    if (!o) return "";
    var num = o.getAttribute("data-num"), n = o.getAttribute("data-n");
    return (num ? num + " " : "") + o.textContent.trim() + (n !== null ? " (" + de_en("{n} Stellen", "{n} passages").replace("{n}", n) + ")" : "");
  }
  function say() {
    if (source.value === target.value) {
      what.textContent = de_en("Bitte zwei verschiedene Kategorien wählen.", "Please choose two different categories.");
      what.classList.add("danger-text");
      return false;
    }
    what.classList.remove("danger-text");
    what.textContent = de_en("„{a}“ geht auf in „{b}“.", "“{a}” goes into “{b}”.").replace("{a}", label(source)).replace("{b}", label(target));
    return true;
  }
  source.addEventListener("change", say);
  target.addEventListener("change", say);
  opener.addEventListener("click", function () {
    if (dialog.showModal && !dialog.open) dialog.showModal();
    [source, target].forEach(function (s) { if (window.tcPicker) window.tcPicker(s); });
    say();
    var first = dialog.querySelector(".tc-pick-search");
    if (first) first.focus();
  });
  dialog.querySelectorAll("[data-tc-merge-close]").forEach(function (b) { b.addEventListener("click", function () { dialog.close(); }); });
  form.addEventListener("submit", function (e) {
    if (!say()) { e.preventDefault(); return; }
    form.querySelector("[data-tc-merge-value]").value = source.value + "," + target.value;
    source.disabled = target.disabled = true;  // only view and merge go into the address
  });
})();

// the diagram of the category system: a click on a category (without dragging it), or Enter, opens a dialog with its
// passages and those of everything below it, loaded a page at a time (Ralf 2026-11-18)
(function () {
  var dialog = document.querySelector("[data-tc-passages-dialog]");
  if (!dialog) return;
  var list = dialog.querySelector("[data-tc-passages-list]"), pager = dialog.querySelector("[data-tc-passages-pager]");
  var per = dialog.querySelector("[data-tc-passages-per]"), state = { url: "", page: 1 }, asked = 0;
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function draw(d) {
    dialog.querySelector("[data-tc-passages-name]").textContent = d.name;
    dialog.querySelector("[data-tc-passages-count]").textContent = de_en("{n} Stellen", "{n} passages").replace("{n}", d.total);
    dialog.querySelector("[data-tc-passages-empty]").hidden = d.total > 0;
    var def = dialog.querySelector("[data-tc-passages-def]");
    def.textContent = d.definition || "";
    def.hidden = !d.definition;
    def.scrollTop = 0;
    list.textContent = "";
    d.rows.forEach(function (r) {
      var li = el("li"), meta = el("p", "muted small");
      li.appendChild(el("p", "", de_en("„", "“") + r.quote + de_en("“", "”")));
      if (r.sub) { meta.appendChild(el("strong", "", r.sub)); meta.appendChild(document.createTextNode(" · ")); }
      meta.appendChild(document.createTextNode(r.where + (r.by ? " · " + r.by : "") + " · "));
      var a = el("a", "", de_en("im Transkript", "in the transcript"));
      a.href = r.url;
      meta.appendChild(a);
      li.appendChild(meta);
      list.appendChild(li);
    });
    list.scrollTop = 0;
    state.page = d.page;
    per.value = String(d.per);
    pager.hidden = d.total <= d.sizes[0];
    dialog.querySelector("[data-tc-passages-page]").textContent = de_en("Seite {p} von {n}", "Page {p} of {n}").replace("{p}", d.page).replace("{n}", d.pages);
    pager.querySelector('[data-tc-passages-go="-1"]').disabled = d.page <= 1;
    pager.querySelector('[data-tc-passages-go="1"]').disabled = d.page >= d.pages;
  }
  function load(page) {
    var mine = ++asked;
    fetch(state.url + "?page=" + page + "&per=" + per.value, { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (d) { if (mine === asked) draw(d); })
      .catch(function () {
        if (mine !== asked) return;
        list.textContent = "";
        list.appendChild(el("li", "danger-text", de_en("Die Stellen ließen sich nicht laden.", "The passages could not be loaded.")));
      });
  }
  function open(node) {
    state.url = node.getAttribute("data-tc-passages");
    list.textContent = "";
    dialog.querySelector("[data-tc-passages-name]").textContent = "";
    dialog.querySelector("[data-tc-passages-count]").textContent = "";
    dialog.querySelector("[data-tc-passages-empty]").hidden = true;
    dialog.querySelector("[data-tc-passages-def]").textContent = "";
    dialog.querySelector("[data-tc-passages-def]").hidden = true;
    pager.hidden = true;
    if (dialog.showModal && !dialog.open) dialog.showModal();
    load(1);
  }
  document.addEventListener("click", function (e) {
    var node = e.target.closest && e.target.closest(".tc-map [data-tc-passages]");
    if (!node || Date.now() - (window.tcDraggedAt || 0) < 500) return;
    open(node);
  });
  document.addEventListener("keydown", function (e) {
    var node = e.target.closest && e.target.closest(".tc-map [data-tc-passages]");
    if (!node || (e.key !== "Enter" && e.key !== " ")) return;
    e.preventDefault();
    open(node);
  });
  per.addEventListener("change", function () { load(1); });
  pager.addEventListener("click", function (e) {
    var go = e.target.closest("[data-tc-passages-go]");
    if (go) load(state.page + Number(go.getAttribute("data-tc-passages-go")));
  });
})();

// A box "Alle" over a list of boxes of one name (data-check-all-box="access"; it has no name itself): ticks or unticks
// them all at once and is half ticked (indeterminate) while only some are. It works on the boxes before the form
// hears of the change, so an autosave form saves them as one step with one "Rückgängig" (Ralf 2026-10-28).
(function () {
  function boxes(all) {
    var name = all.getAttribute("data-check-all-box");
    return Array.prototype.filter.call(all.form ? all.form.querySelectorAll('input[type="checkbox"]') : [],
      function (b) { return b.name === name && !b.disabled; });
  }
  function show(all) {
    var list = boxes(all), on = list.filter(function (b) { return b.checked; }).length;
    all.checked = list.length > 0 && on === list.length;
    all.indeterminate = on > 0 && on < list.length;
  }
  document.querySelectorAll("[data-check-all-box]").forEach(function (all) {
    show(all);
    all.addEventListener("change", function () {  // on the box itself: before the form's listeners on the document
      boxes(all).forEach(function (b) { b.checked = all.checked; });
      all.indeterminate = false;
    });
    if (all.form) all.form.addEventListener("change", function (e) {
      if (e.target !== all && e.target.name === all.getAttribute("data-check-all-box")) show(all);
    });
  });
})();
