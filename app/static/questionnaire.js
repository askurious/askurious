// The questionnaire page (editor/index.html, architecture review 2026-11-29, E9): the palette and its search, adding
// and dragging elements and blocks, the sidebars, block names, renaming a variable in place and the construct ideas
// of the pre-launch check. Loaded only by that page after app.js, whose helpers it uses (de_en, csrfToken,
// pointerDrag, postAndGo, flash ...). The code is moved unchanged from app.js.

// The questionnaire on a phone: "⋯" of a row opens its tools (↑ ↓, other block, bin) at its top right; a click
// elsewhere or Escape closes them (UI audit 2026-10-12, U56)
(function () {
  function close(except) {
    document.querySelectorAll(".item-row.tools-open").forEach(function (row) {
      if (row === except) return;
      row.classList.remove("tools-open");
      var b = row.querySelector("[data-row-menu]");
      if (b) b.setAttribute("aria-expanded", "false");
    });
  }
  document.addEventListener("click", function (e) {
    if (!e.target.closest) return;
    if (e.target.closest(".item-row.tools-open > .toolbar")) return;  // a tool: its form goes as it is
    var btn = e.target.closest("[data-row-menu]");
    var row = btn && btn.closest(".item-row");
    close(row);
    if (!row) return;
    var open = row.classList.toggle("tools-open");
    btn.setAttribute("aria-expanded", open ? "true" : "false");
  });
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Escape") return;
    var open = document.querySelector(".item-row.tools-open");
    if (!open) return;
    close(null);
    var b = open.querySelector("[data-row-menu]");
    if (b) b.focus();
  });
})();

// ---------------------------------------------------------------------------
// Questionnaire editor: palette clicks, dragging of new and existing items, and of blocks
(function () {
  var grid = document.querySelector("[data-editor]");
  if (!grid) return;
  var csrf = csrfToken();
  var addUrl = grid.dataset.addUrl;      // .../blocks/0/items?lang=..
  var placeUrl = grid.dataset.placeUrl;  // .../items/0/place?lang=..
  var blockPlaceUrl = grid.dataset.blockPlaceUrl;  // .../blocks/0/place?lang=..

  function post(url, data) {
    var body = new FormData();
    Object.keys(data).forEach(function (k) { body.append(k, data[k]); });
    body.append("csrf_token", csrf);
    return postAndGo(url, body);  // the server redirects to the right place
  }
  // An element from the palette. A page break has no page of its own to open: the questionnaire loads anew with
  // "#item-..." and shows it where the person was (ADDED, read at the end of this part)
  var movedKey = "editor-moved:" + location.pathname, ADDED = "#added";
  function add(blockId, data) {
    try { if (data.type === "page_break") sessionStorage.setItem(movedKey, ADDED); } catch (err) { /* storage unavailable */ }
    post(urlFor(addUrl, blockId), data);
  }
  function urlFor(template, id) { return template.replace(/\/0\//, "/" + id + "/"); }

  // "Skala mit KI entwerfen": a dialog asks for the construct idea, then the server drafts the items
  var dialog = document.querySelector("[data-ai-dialog]");
  function openAiDialog(blockId, position, idea) {
    if (!dialog) return;
    var form = dialog.querySelector("[data-ai-form]");
    form.action = urlFor(form.dataset.url, blockId);
    form.querySelector("[name=position]").value = position;
    if (idea) form.querySelector("[name=idea]").value = idea;
    dialog.showModal();
    form.querySelector("[name=idea]").focus();
  }
  window.openAiDialog = function (idea) {
    var blocks = document.querySelectorAll(".block[data-block-id]");
    var block = document.querySelector(".block.is-active[data-block-id]") || blocks[blocks.length - 1];
    if (block) openAiDialog(block.dataset.blockId, "", idea);
  };
  if (dialog) dialog.querySelector("[data-ai-cancel]").addEventListener("click", function () { dialog.close(); });

  // The "active" block receives clicked palette items
  function activate(block) {
    document.querySelectorAll(".block.is-active").forEach(function (b) { b.classList.remove("is-active"); });
    block.classList.add("is-active");
    showInsertionTarget();
  }
  function showInsertionTarget() {
    var blocks = grid.querySelectorAll(".block[data-block-id]");
    var block = grid.querySelector(".block.is-active[data-block-id]") || blocks[blocks.length - 1];
    var hint = grid.querySelector("[data-insertion-target]");
    if (hint) hint.textContent = block ? de_en("Einfügen am Ende von: ", "Insert at the end of: ") +
      ((block.querySelector('[name="title"]') || {}).value || block.dataset.insertionLabel || block.id) :
      de_en("Zuerst einen Block anlegen.", "Create a block first.");
  }
  showInsertionTarget();
  grid.addEventListener("input", function (e) { if (e.target.matches("[data-block-name]")) showInsertionTarget(); });
  document.querySelectorAll(".block[data-block-id]").forEach(function (b) {
    b.addEventListener("mousedown", function () { activate(b); });
    b.addEventListener("focusin", function () { activate(b); });
  });

  // Folding a block (user test 2026-10-27, point 6): ▾/▸ before its name; the folded ones are remembered per
  // survey in this browser. What is added to a folded block, or dragged over it for a moment, unfolds it.
  var foldKey = "editor-folded:" + location.pathname.split("/editor")[0];
  function folded() {
    try { return JSON.parse(localStorage.getItem(foldKey) || "[]"); } catch (err) { return []; }
  }
  function setFold(block, fold) {
    block.classList.toggle("is-folded", fold);
    var btn = block.querySelector("[data-block-fold]");
    if (btn) btn.setAttribute("aria-expanded", fold ? "false" : "true");
    var ids = folded().filter(function (id) { return id !== block.dataset.blockId; });
    if (fold) ids.push(block.dataset.blockId);
    try { localStorage.setItem(foldKey, JSON.stringify(ids)); } catch (err) { /* storage unavailable */ }
  }
  function unfold(block) { if (block && block.classList.contains("is-folded")) setFold(block, false); }
  folded().forEach(function (id) {
    var b = document.querySelector('.block[data-block-id="' + id + '"]');
    if (b && b.querySelector("[data-block-fold]")) setFold(b, true);
  });
  document.addEventListener("click", function (e) {
    var btn = e.target.closest("[data-block-fold]");
    if (!btn) return;
    var block = btn.closest(".block");
    setFold(block, !block.classList.contains("is-folded"));
  });

  // A click anywhere on a row opens the element; pressing and moving still drags it (pointerDrag swallows the
  // click that ends a drag). What has its own job in the row (buttons, links, badges, fields) keeps it; selected
  // text is not a click (user test 2026-10-27, point 4)
  grid.addEventListener("click", function (e) {
    var row = e.target.closest(".item-row[data-drag]");
    if (!row || e.defaultPrevented || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey) return;
    if (e.target.closest("a, button, input, select, textarea, label, summary, .badge, .drag-handle, .toolbar, [contenteditable=true]")) return;
    var sel = window.getSelection && window.getSelection();
    if (sel && String(sel).trim()) return;
    var link = row.querySelector("a.item-code[href]");
    if (link) location.href = link.href;
  });

  // "+" next to a palette element adds it at the end of the highlighted block
  // (delegated: construct rows are re-rendered by the sidebar search)
  document.addEventListener("click", function (e) {
    var btn = e.target.closest(".palette-add");
    if (!btn) return;
    var blocks = document.querySelectorAll(".block[data-block-id]");
    var block = document.querySelector(".block.is-active[data-block-id]") || blocks[blocks.length - 1];
    if (!block) { alertNoBlock(); return; }
    unfold(block);
    if (btn.dataset.type === "ai_scale") { openAiDialog(block.dataset.blockId, ""); return; }
    add(block.dataset.blockId, { type: btn.dataset.type });
  });
  function alertNoBlock() {
    var empty = document.querySelector(".empty-state");
    if (empty) empty.classList.add("flash-warning");
  }

  // ---- Dragging: palette elements, the questionnaire's elements, and blocks (pointerDrag in app.js) ----
  // An element is taken anywhere on its row and a block anywhere on its head, except on what is clicked or
  // typed into. Nothing moves on the page while dragging: lines show where the drop goes, the server does
  // the move.
  var canvas = grid.querySelector(".canvas");
  var CONTROLS = "button, input, select, textarea, label, summary, a.button, [contenteditable=true]";
  var REACH = 10, OUTSIDE = 26;
  var drag = null;  // what is being dragged: { kind: "new" | "item" | "block", el, type, x, y, target, ... }

  var marker = document.createElement("li");  // between the elements of a block
  marker.className = "drop-marker";
  var blockMarker = document.createElement("div");  // between the blocks, for a dragged block
  blockMarker.className = "block-drop-marker";
  var gapMarker = document.createElement("div");  // between the blocks, for an element: it gets a block of its own
  gapMarker.className = "block-gap-marker";
  gapMarker.innerHTML = "<span>" + de_en("Neuer Block", "New block") + "</span>";

  function keepInPlace(el, change) {  // run `change`, then scroll so that `el` stays where it is on screen
    var top = el.getBoundingClientRect().top;
    change();
    canvas.scrollTop += el.getBoundingClientRect().top - top;
    window.scrollBy(0, el.getBoundingClientRect().top - top);  // narrow screens: the page scrolls, not the canvas
  }
  function isBlock(el) { return el && el.classList.contains("block") ? el : null; }
  function rowsOf(list) {  // the block's elements without the dragged one
    return Array.prototype.filter.call(list.querySelectorAll(":scope > .item-row"), function (r) { return !drag || r !== drag.el; });
  }
  function indexAt(list, y) {
    var rows = rowsOf(list);
    for (var i = 0; i < rows.length; i++) {
      var box = rows[i].getBoundingClientRect();
      if (y < box.top + box.height / 2) return { index: i, before: rows[i] };
    }
    return { index: rows.length, before: list.querySelector(":scope > .drop-hint") };
  }

  function sourceAt(el) {
    if (!el || !el.closest) return null;
    if (!el.closest(".drag-handle") && el.closest(CONTROLS)) return null;
    var piece = el.closest(".palette-item");
    if (piece) return { kind: "new", el: piece, type: piece.dataset.type };
    var row = el.closest(".item-row[data-drag]");
    if (row) return { kind: "item", el: row };
    var head = el.closest(".block-head");
    if (head && head.querySelector("[data-block-handle]")) return { kind: "block", el: head.closest(".block") };
    return null;
  }

  // Where an element would go: into a block's list, or between two blocks (also before the first and after
  // the last one of an area) into a new block. The strip between two blocks reaches a little into both.
  function itemTarget() {
    var area = canvas.getBoundingClientRect(), x = drag.x, y = drag.y;
    if (x < area.left || x > area.right || y < area.top || y > area.bottom) return null;
    var home = drag.kind === "item" ? drag.el.closest(".block") : null;
    var alone = home && home.querySelectorAll(".item-row").length === 1;  // a block of its own already
    var blocks = canvas.querySelectorAll(".block[data-drag-id]");
    for (var i = 0; i < blocks.length; i++) {
      var b = blocks[i], box = b.getBoundingClientRect();
      if (!box.height) continue;  // in a closed section
      var prev = isBlock(b.previousElementSibling), next = isBlock(b.nextElementSibling);
      var below = next ? next.getBoundingClientRect().top : box.bottom + 18;
      var gap = null;
      if (!prev && y >= box.top - OUTSIDE && y < box.top + REACH) gap = { block: b, mode: "before", y: box.top - 9 };
      else if (y >= box.bottom - REACH && y < (next ? below + REACH : box.bottom + OUTSIDE)) gap = { block: b, mode: "after", y: (box.bottom + below) / 2 };
      if (gap) {
        if (drag.type === "ai_scale") return null;  // its dialog adds to an existing block
        if (alone && (b === home || (gap.mode === "after" && next === home))) return null;
        return gap;
      }
      if (y < box.top || y >= box.bottom) continue;
      var list = b.querySelector("[data-dropzone]");
      if (!list) return null;  // the consent stays alone in its block
      var pos = indexAt(list, y);
      // dropped where it already is: nothing to do
      if (b === home && pos.index === Array.prototype.indexOf.call(list.querySelectorAll(":scope > .item-row"), drag.el)) return null;
      return { block: b, list: list, index: pos.index, before: pos.before };
    }
    return null;
  }
  // Where a block would go: before or after the nearest block. Meanwhile the blocks show only their heads.
  function blockTarget() {
    var target = null, mode = null;
    Array.prototype.some.call(canvas.querySelectorAll(".block[data-drag-id]"), function (b) {
      var box = b.getBoundingClientRect();
      if (!box.height) return false;  // in a closed section
      target = b;
      mode = drag.y < box.top + box.height / 2 ? "before" : "after";
      return mode === "before";
    });
    return target && target !== drag.el ? { block: target, mode: mode } : null;  // onto itself: stays
  }

  function clearMarks() {
    [marker, blockMarker, gapMarker].forEach(function (m) { if (m.parentNode) m.parentNode.removeChild(m); });
  }
  function update() {
    // a closed separated section opens under the pointer, so that something can be dropped there
    var under = document.elementFromPoint(drag.x, drag.y);
    var closed = under && under.closest("details[data-area]:not([open]):not(.trash-area)");
    if (closed) closed.open = true;
    // a folded block opens when an element rests over it for a moment
    var shut = drag.kind !== "block" && under && under.closest(".block.is-folded");
    if (shut !== drag.shut) {
      clearTimeout(drag.shutTimer);
      drag.shut = shut;
      if (shut) drag.shutTimer = setTimeout(function () { unfold(shut); if (drag) update(); }, 600);
    }
    clearMarks();
    var t = drag.target = drag.kind === "block" ? blockTarget() : itemTarget();
    if (!t) return;
    if (drag.kind === "block") t.block.parentNode.insertBefore(blockMarker, t.mode === "before" ? t.block : t.block.nextSibling);
    else if (t.list) t.list.insertBefore(marker, t.before);
    else {
      var area = canvas.getBoundingClientRect(), box = t.block.getBoundingClientRect();
      gapMarker.style.top = (t.y - area.top + canvas.scrollTop) + "px";
      gapMarker.style.left = (box.left - area.left + canvas.scrollLeft) + "px";
      gapMarker.style.width = box.width + "px";
      canvas.appendChild(gapMarker);
    }
  }

  function drop() {
    var t = drag.target;
    if (!t) return;
    var blockId = t.block.dataset.dragId;
    // after the reload the page shows what was moved, marked briefly
    try { if (drag.kind !== "new") sessionStorage.setItem(movedKey, drag.el.id); } catch (err) { /* storage unavailable */ }
    if (drag.kind === "block") { post(urlFor(blockPlaceUrl, drag.el.dataset.dragId), { target: blockId, mode: t.mode }); return; }
    clearTimeout(drag.shutTimer);
    if (t.list) unfold(t.block);  // shows where the element went
    var where = t.list ? { position: t.index } : { new_block: t.mode };
    if (drag.kind === "item") {
      where.block_id = blockId;
      post(urlFor(placeUrl, drag.el.dataset.itemId), where);
    } else if (drag.type === "ai_scale") {
      openAiDialog(blockId, t.index);
    } else {
      where.type = drag.type;
      add(blockId, where);
    }
  }

  pointerDrag({
    source: sourceAt,
    scroller: function () { return /auto|scroll/.test(getComputedStyle(canvas).overflowY) ? canvas : null; },  // narrow screens: the window
    start: function (d) {
      drag = d;
      d.el.classList.add("is-dragged");
      d.ghost = document.createElement("div");
      if (d.kind === "block") {
        var name = d.el.querySelector("[data-block-name]"), meta = d.el.querySelector(".block-meta, .label-title");
        d.ghost.textContent = (name && name.value.trim()) || (meta ? meta.textContent.split("·")[0].trim() : de_en("Block", "Block"));
        keepInPlace(d.el, function () { grid.classList.add("dragging-block"); });
      } else {
        d.ghost.appendChild((d.el.querySelector(".item-main") || d.el).cloneNode(true));
      }
    },
    move: update,
    drop: drop,
    end: function (d) {
      clearTimeout(d.shutTimer);
      clearMarks();
      if (grid.classList.contains("dragging-block")) keepInPlace(d.el, function () { grid.classList.remove("dragging-block"); });
      d.el.classList.remove("is-dragged");
      drag = null;
    },
  });
  // not the browser's own dragging of links and images in a row
  grid.addEventListener("dragstart", function (e) { if (sourceAt(e.target)) e.preventDefault(); });

  // Keep the scroll position when the page reloads after an action
  var key = "editor-scroll:" + location.pathname;
  try {
    // on wide screens the middle column scrolls, not the window (editor as an app shell)
    var middle = document.querySelector(".canvas");
    var inner = middle && /auto|scroll/.test(getComputedStyle(middle).overflowY) ? middle : null;
    var y = sessionStorage.getItem(key), movedId = sessionStorage.getItem(movedKey) || "", added = movedId === ADDED;
    if (added) movedId = location.hash.slice(1);
    if (y && (added || !location.hash)) { if (inner) inner.scrollTop = parseInt(y, 10); else window.scrollTo(0, parseInt(y, 10)); }
    window.addEventListener("beforeunload", function () {
      sessionStorage.setItem(key, String(inner ? inner.scrollTop : window.scrollY));
    });
    // ... and after a drag or a new page break, the page comes back showing what was moved or added, marked briefly
    var moved = document.getElementById(movedId);
    sessionStorage.removeItem(movedKey);
    if (moved) {
      moved.scrollIntoView({ block: moved.classList.contains("block") ? "center" : "nearest" });
      moved.classList.add("is-here");
      setTimeout(function () { moved.classList.remove("is-here"); }, 2500);
    }
  } catch (err) { /* storage unavailable */ }
})();

// Editor sidebars (left palette, right pre-launch check): drag to resize, button to collapse.
// Width and state are remembered per browser.
(function () {
  var grid = document.querySelector("[data-editor]");
  if (!grid) return;
  var CONF = { left: { min: 180, max: 440, def: 280, dir: 1 }, right: { min: 220, max: 480, def: 270, dir: -1 } };
  function load(key, fallback) { try { var v = localStorage.getItem(key); return v === null ? fallback : v; } catch (e) { return fallback; } }
  function save(key, v) { try { localStorage.setItem(key, v); } catch (e) { /* storage unavailable */ } }
  Object.keys(CONF).forEach(function (side) {
    var c = CONF[side], prop = "--" + side + "-w";
    var handle = document.querySelector('[data-sidebar-resizer="' + side + '"]');
    var toggle = document.querySelector('[data-sidebar-toggle="' + side + '"]');
    var bar = document.querySelector('[data-sidebar="' + side + '"]');
    if (!handle || !toggle || !bar) return;
    function width() { return parseInt(getComputedStyle(grid).getPropertyValue(prop), 10); }
    // no wider than the column is shown (app.css caps it at a share of the window): a width past the cap would
    // change nothing visible, and dragging back would first have to undo it
    function setWidth(w) {
      w = Math.max(c.min, Math.min(c.max, Math.round(w)));
      grid.style.setProperty(prop, w + "px");
      var shown = Math.round(bar.getBoundingClientRect().width);
      if (shown && shown < w) { w = Math.max(c.min, shown); grid.style.setProperty(prop, w + "px"); }
      handle.setAttribute("aria-valuenow", w);
      handle.setAttribute("aria-valuetext", de_en("{n} Pixel breit", "{n} pixels wide").replace("{n}", w));
      return w;
    }
    function setCollapsed(on) {
      grid.classList.toggle(side + "-collapsed", on);
      toggle.setAttribute("aria-expanded", on ? "false" : "true");
      if (on) grid.style.removeProperty(prop); else setWidth(parseInt(load("editor-" + side + "-w", c.def), 10));
    }
    setCollapsed(load("editor-" + side + "-collapsed", "0") === "1");
    toggle.addEventListener("click", function () {
      var on = !grid.classList.contains(side + "-collapsed");
      setCollapsed(on); save("editor-" + side + "-collapsed", on ? "1" : "0");
    });
    var startX, startW;
    handle.addEventListener("pointerdown", function (e) {
      startX = e.clientX; startW = bar.getBoundingClientRect().width;
      handle.setPointerCapture(e.pointerId); grid.classList.add("resizing"); e.preventDefault();
    });
    handle.addEventListener("pointermove", function (e) {
      if (grid.classList.contains("resizing")) setWidth(startW + c.dir * (e.clientX - startX));
    });
    handle.addEventListener("pointerup", function () { grid.classList.remove("resizing"); save("editor-" + side + "-w", width()); });
    handle.addEventListener("dblclick", function () { save("editor-" + side + "-w", setWidth(c.def)); });
    handle.addEventListener("keydown", function (e) {
      var d = e.key === "ArrowLeft" ? -20 : e.key === "ArrowRight" ? 20 : 0;
      if (!d) return;
      save("editor-" + side + "-w", setWidth(width() + c.dir * d)); e.preventDefault();
    });
  });
})();

// Palette: a feedback that just became possible (the IAT-Ergebnis once there is an IAT) says "neu" and its group
// count lights up, until it is used once; the browser remembers that (a convenience: without storage it says "neu")
(function () {
  var rows = document.querySelectorAll("[data-palette-new]");
  if (!rows.length) return;
  var seen = [];
  try { seen = JSON.parse(localStorage.getItem("askurious-palette-seen") || localStorage.getItem("queryous-palette-seen") || "[]"); } catch (e) { seen = []; }
  rows.forEach(function (row) {
    var key = row.getAttribute("data-palette-new");
    if (seen.indexOf(key) >= 0) return;
    row.querySelector(".palette-new-badge").hidden = false;
    var count = row.closest("[data-palette-group]") && row.closest("[data-palette-group]").querySelector("[data-pg-count]");
    if (count) count.classList.add("pg-count-new");
    function used() {
      if (seen.indexOf(key) < 0) seen.push(key);
      try { localStorage.setItem("askurious-palette-seen", JSON.stringify(seen)); } catch (e) { /* stays "neu" */ }
    }
    row.addEventListener("click", used);
    row.addEventListener("dragstart", used);
  });
})();

// Phones (one column, the palette below the whole questionnaire): "+ Element" in a block shows the palette right under
// that block, and its "+" adds there (the click made the block the active one). Pressed again, or on a wide screen, the
// palette goes back to its column (UI/UX audit 2026-10-09, X29).
(function () {
  var side = document.querySelector(".editor-grid > .sidebar-left");
  if (!side || !document.querySelector("[data-block-palette]")) return;
  var home = document.createComment("palette");
  side.parentNode.insertBefore(home, side);
  function back() {
    if (home.nextSibling !== side) home.parentNode.insertBefore(side, home.nextSibling);
    document.querySelectorAll("[data-block-palette]").forEach(function (b) { b.setAttribute("aria-expanded", "false"); });
  }
  document.addEventListener("click", function (e) {
    var button = e.target.closest("[data-block-palette]");
    if (!button) return;
    var open = button.getAttribute("aria-expanded") === "true";
    back();
    if (open) return;
    button.closest(".block").after(side);
    button.setAttribute("aria-expanded", "true");
    side.scrollIntoView({ block: "start" });
  });
  var wide = window.matchMedia("(min-width: 801px)");
  if (wide.addEventListener) wide.addEventListener("change", back);
})();

// Palette: one search for all groups (types filtered here, constructs full-text on the server),
// collapsible groups (state remembered in this browser)
(function () {
  var input = document.querySelector("[data-palette-search]");
  if (!input) return;
  var groups = Array.prototype.slice.call(document.querySelectorAll("[data-palette-group]"));
  var KEY = "palette-collapsed";
  function loadCollapsed() { try { return JSON.parse(localStorage.getItem(KEY) || "[]"); } catch (e) { return []; } }
  function saveCollapsed(list) { try { localStorage.setItem(KEY, JSON.stringify(list)); } catch (e) { /* storage blocked (private window): this visit only */ } }
  function setOpen(group, open) {
    group.classList.toggle("is-collapsed", !open);
    group.querySelector("[data-pg-toggle]").setAttribute("aria-expanded", open ? "true" : "false");
  }
  var collapsed = loadCollapsed();
  groups.forEach(function (g) {
    setOpen(g, collapsed.indexOf(g.dataset.paletteGroup) < 0);
    g.querySelector("[data-pg-toggle]").addEventListener("click", function () {
      var open = g.classList.contains("is-collapsed");
      setOpen(g, open);
      if (!input.value.trim()) {  // remember only the user's own choice, not the search state
        var list = loadCollapsed().filter(function (k) { return k !== g.dataset.paletteGroup; });
        if (!open) list.push(g.dataset.paletteGroup);
        saveCollapsed(list);
      }
    });
  });
  function norm(s) { return s.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, ""); }
  var typeRows = document.querySelectorAll("[data-palette] .palette-row");
  typeRows.forEach(function (r) { r.dataset.norm = norm(r.dataset.search || ""); });
  function groupOf(el) { return el.closest("[data-palette-group]"); }
  function applyGroupState(q) {
    groups.forEach(function (g) {
      var rows = g.querySelectorAll(".palette-row");
      var shown = Array.prototype.filter.call(rows, function (r) { return !r.hidden; }).length;
      var empty = g.querySelector("[data-pg-empty]");
      if (q) {
        g.querySelector("[data-pg-count]").textContent = shown;
        empty.hidden = shown > 0;
        setOpen(g, shown > 0);               // while searching: groups with hits open, others closed
      } else {
        empty.hidden = true;
        if (g.dataset.paletteGroup !== "constructs") g.querySelector("[data-pg-count]").textContent = rows.length;
        setOpen(g, loadCollapsed().indexOf(g.dataset.paletteGroup) < 0);
      }
      g.classList.toggle("no-hits", !!q && !shown);
    });
  }
  // constructs: server-side full-text search
  var results = document.querySelector("[data-construct-results]");
  var initial = results ? results.innerHTML : "";
  var initialCount = results ? groupOf(results).querySelector("[data-pg-count]").textContent : "";
  var timer = null, seq = 0;
  var parts = results ? results.closest(".pg-body").querySelector("[data-construct-icons]") : null;
  function part(name) { var el = parts && parts.content.querySelector("[data-part=" + name + "]"); return el ? el.innerHTML : ""; }
  function rowsHtml(rows) {
    var icon = '<span class="item-icon">' + part("icon") + '</span>', plus = part("plus"), star = part("star");
    return rows.map(function (c) {
      return '<li class="palette-row"><div class="palette-item" data-type="construct:' + esc(c.key) +
        '" title="' + esc(c.name) + de_en(' (ziehen)', ' (drag)') + '">' + icon + '<span><strong>' + esc(c.name) + '</strong><span class="desc">' +
        esc(c.source) + (c.by && !c.starred ? esc(de_en(" · empfohlen von " + c.by, " · recommended by " + c.by)) : "") +
        '</span></span></div><button type="button" class="icon-btn star-btn" data-star="' + esc(c.star_url) +
        '" aria-pressed="' + (c.starred ? "true" : "false") + '" title="' +
        (c.starred ? de_en("Favorit: Steht in dieser Liste. Klicken entfernt den Stern.", "Favourite: listed here. A click removes the star.")
                   : de_en("Als Favorit merken: Steht dann in dieser Liste", "Mark as favourite: it is then listed here")) +
        '" aria-label="' + esc(c.name) + ": " + (c.starred ? de_en("Favorit entfernen", "remove favourite") : de_en("als Favorit merken", "mark as favourite")) + '">' + star +
        '</button><button type="button" class="icon-btn palette-add" data-type="construct:' +
        esc(c.key) + '" title="' + de_en(esc(c.name) + ' am Ende des zuletzt angeklickten Blocks einfügen (sonst des letzten)',
                                         'Insert ' + esc(c.name) + ' at the end of the block clicked last (otherwise of the last block)') +
        '" aria-label="' + de_en(esc(c.name) + ' hinzufügen', 'Add ' + esc(c.name)) + '">' + plus + '</button></li>';
    }).join("");
  }
  function render(rows) { results.innerHTML = rowsHtml(rows); }
  // star: favourites are the constructs listed without a search; the server answers with that list
  var csrf = csrfToken();
  if (results) results.addEventListener("click", function (e) {
    var btn = e.target.closest("[data-star]");
    if (!btn || btn.disabled) return;
    btn.disabled = true;
    var body = new FormData(); body.append("csrf_token", csrf); body.append("json", "1");
    var boxEl = document.querySelector("[data-construct-box]");  // the survey: its organisation's list comes back too
    if (boxEl && boxEl.dataset.survey) body.append("survey", boxEl.dataset.survey);
    fetch(btn.dataset.star, { method: "POST", body: body, credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (data) {
        initial = rowsHtml(data.sidebar);
        if (!input.value.trim()) { results.innerHTML = initial; return; }
        btn.disabled = false;  // while searching the hits stay; only this star changes
        btn.setAttribute("aria-pressed", data.starred ? "true" : "false");
        btn.title = data.starred ? de_en("Favorit: Steht in dieser Liste. Klicken entfernt den Stern.", "Favourite: listed here. A click removes the star.")
                                 : de_en("Als Favorit merken: Steht dann in dieser Liste", "Mark as favourite: it is then listed here");
      })
      .catch(function (err) { btn.disabled = false; actionFailed(parseInt(err && err.message, 10) || 0, de_en("Der Stern wurde nicht gespeichert.", "The star was not saved.")); });
  });
  function searchConstructs(q, now) {
    clearTimeout(timer);
    var mine = ++seq;
    if (!results) return Promise.resolve();
    if (!q.trim()) {
      results.innerHTML = initial;
      groupOf(results).querySelector("[data-pg-count]").textContent = initialCount;
      return Promise.resolve();
    }
    return new Promise(function (resolve) {
      timer = setTimeout(function () {
        fetch(results.dataset.url + "?limit=8&q=" + encodeURIComponent(q), { credentials: "same-origin" })
          .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
          .then(function (rows) {
            if (mine !== seq) return;  // a newer search is under way
            render(rows);
            applyGroupState(input.value.trim());
            resolve();
          })
          .catch(function () {  // server not reachable or signed out: say so instead of showing old hits
            if (mine !== seq) return;
            results.innerHTML = '<li class="area-empty">' + de_en("Die Suche in der Sammlung ist gerade nicht erreichbar. Bitte später erneut versuchen.",
                                                                  "The search in the collection cannot be reached right now. Please try again later.") + '</li>';
            resolve();
          });
      }, now ? 0 : 150);
    });
  }
  function filterTypes() {
    var words = norm(input.value).split(/\s+/).filter(Boolean);
    typeRows.forEach(function (r) {
      r.hidden = !words.every(function (w) { return r.dataset.norm.indexOf(w) >= 0; });
    });
  }
  input.addEventListener("input", function () {
    filterTypes();
    if (!input.value.trim()) searchConstructs("");
    applyGroupState(input.value.trim());
    if (input.value.trim()) searchConstructs(input.value);  // updates the construct group when the answer arrives
  });
  input.addEventListener("keydown", function (e) {
    if (e.key === "Escape") {
      input.value = "";
      filterTypes();
      searchConstructs("");
      applyGroupState("");
    }
    if (e.key === "Enter") e.preventDefault(); // Search never changes the questionnaire.
    if (e.key === "ArrowDown") {
      e.preventDefault();
      var btn = Array.prototype.find.call(document.querySelectorAll("[data-palette-group] .palette-add"), function (b) {
        return !b.closest(".palette-row").hidden && !b.closest(".palette-group").classList.contains("is-collapsed");
      });
      if (btn) btn.focus(); // Choose a named result; Enter then activates that button.
    }
  });
})();

// Block names: save on Enter or when leaving the field; a new block ("#rename-<id>") gets its name selected
(function () {
  // The form holds the name and all ticks as the page showed them. "changed" names the field the person changed,
  // and only that one is saved: a page opened a while ago does not put the others back (editor.update_block).
  // A tick clicked while the name is being typed sends both names: the second sending replaces the first.
  function save(field) {
    var mark = document.createElement("input");
    mark.type = "hidden";
    mark.name = "changed";
    mark.value = field.name;
    field.form.appendChild(mark);
    field.form.submit();
  }
  window.addEventListener("pageshow", function (e) {  // back to this page as it was left: nothing is changed yet
    if (e.persisted) document.querySelectorAll(".block-form input[name=changed]").forEach(function (m) { m.remove(); });
  });
  document.querySelectorAll("[data-block-name]").forEach(function (input) {
    var initial = input.value;
    input.addEventListener("keydown", function (e) {
      if (e.key === "Enter") { e.preventDefault(); if (input.value !== initial) save(input); else input.blur(); }
      if (e.key === "Escape") { input.value = initial; input.blur(); }
    });
    input.addEventListener("blur", function () { if (input.value.trim() !== initial.trim()) save(input); });
  });
  // the ticks and times in a block's settings save at once and in place: the page is not loaded anew, the fold
  // stays open and the focus where it was (UX review 2026-12, E3). Without fetch the form goes as before.
  function saveInPlace(field) {
    if (!window.fetch || !window.FormData) { save(field); return; }
    var form = field.form, data = new FormData(form), source = form.closest(".block") || form;
    data.append("changed", field.name);
    data.append("autosave", "1");
    saveState(source, "busy");
    fetch(form.action, { method: "POST", body: data, credentials: "same-origin",
                         headers: { "X-Requested-With": "fetch", Accept: "application/json" } })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (d) {
        if (d.status !== "saved") {
          var text = d.message || de_en("Nicht gespeichert", "Not saved");
          if (!saveState(source, d.status === "conflict" ? "conflict" : "invalid", text, field)) pageError(text);
          return;
        }
        (d.notes || []).forEach(function (n) { flash(n, "warning"); });
        undoArrows(d.undo, d.redo);
        saveState(source, d.notes && d.notes.length ? "warn" : "ok",
                  d.notes && d.notes.length ? d.notes.join(" ") : de_en("Gespeichert ", "Saved ") + d.at, field);
        summary(form);
      })
      .catch(function () {
        var text = de_en("Nicht gespeichert: keine Verbindung. Die Seite neu laden und erneut versuchen.",
                         "Not saved: no connection. Reload the page and try again.");
        if (!saveState(source, "error", text, field)) pageError(text);
      });
  }
  // the line of the fold names what is set ("· zufällige Reihenfolge"): taken from the page as it is now
  function summary(form) {
    var block = form.closest(".block"), line = block && block.querySelector(".block-settings > summary > span");
    if (!line || !block.id || !window.DOMParser) return;
    fetch(location.pathname + location.search, { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.text() : null; })
      .then(function (html) {
        var fresh = html && new DOMParser().parseFromString(html, "text/html").getElementById(block.id);
        var freshLine = fresh && fresh.querySelector(".block-settings > summary > span");
        if (freshLine) line.innerHTML = freshLine.innerHTML;
      })
      .catch(function () { /* the line follows with the next load of the page */ });
  }
  document.querySelectorAll("[data-block-option]").forEach(function (box) {
    box.addEventListener("change", function () { saveInPlace(box); });
  });
  var m = location.hash.match(/^#rename-(\d+)$/);
  if (m) {
    var block = document.getElementById("block-" + m[1]);
    var input = block && block.querySelector("[data-block-name]");
    if (input) { block.scrollIntoView({ block: "center" }); input.focus(); input.select(); }
  }
})();

// Questionnaire page: the pencil beside a variable name turns the name into a field, in place (editor.rename_item).
// Enter saves, Esc takes the old name back; what speaks against a name stands under the field, typed (the rule and
// the names taken, as on the element's page: data-varname in app.js) or from the server. A new name loads the page anew:
// the labels of the row and the conditions of other rows name it too.
(function () {
  var grid = document.querySelector("[data-editor]");
  if (!grid) return;
  var KEY = "code-renamed";
  function names(but) {
    return Array.prototype.filter.call(grid.querySelectorAll(".block .item-code"), function (a) { return a !== but; })
      .map(function (a) { return a.textContent.trim(); });
  }
  function open(btn) {
    var link = btn.previousElementSibling, old = link.textContent.trim(), busy = false;
    var input = document.createElement("input");
    input.className = "code-field"; input.value = old; input.maxLength = 64; input.spellcheck = false;
    input.setAttribute("aria-label", de_en("Variablenname", "Variable name"));
    input.dataset.varname = "full"; input.dataset.taken = JSON.stringify(names(link));
    function close() {
      if (!input.isConnected) return;  // taking the field out blurs it: once is enough
      var msg = input.parentNode.querySelector(":scope > .varname-msg");
      if (msg) msg.remove();
      link.hidden = false; btn.hidden = false; btn.focus(); input.remove();
    }
    function problem(text) {
      var msg = input.parentNode.querySelector(":scope > .varname-msg");
      if (!msg) { msg = document.createElement("span"); msg.className = "varname-msg"; input.insertAdjacentElement("afterend", msg); }
      msg.setAttribute("role", "alert"); msg.textContent = text; msg.hidden = false;
      input.classList.add("is-invalid"); input.focus();
    }
    function save() {
      var value = input.value.trim();
      if (busy) return;
      if (value === old) return close();
      if (!value || input.classList.contains("is-invalid")) return input.focus();
      busy = true;
      var body = new FormData();
      body.append("code", value); body.append("csrf_token", csrfToken());
      // editor.rename_item: the address of the element (the link of the name) + "/code", with its ?lang=
      var url = new URL(link.href, location.href);
      url.pathname = url.pathname.replace(/\/$/, "") + "/code";
      fetch(url.href, { method: "POST", body: body, credentials: "same-origin" })
        .then(function (r) { if (!r.ok) throw r.status; return r.json(); })
        .then(function (d) {
          busy = false;
          if (d.problem) return problem(d.problem);
          try { sessionStorage.setItem(KEY, btn.closest(".item-row").id); } catch (e) { /* storage blocked (private window): this visit only */ }
          location.reload();
        }).catch(function (status) { busy = false; actionFailed(typeof status === "number" ? status : 0, de_en("Der Variablenname wurde nicht geändert", "The variable name was not changed")); });
    }
    input.addEventListener("keydown", function (e) {
      if (e.key === "Enter") { e.preventDefault(); save(); }
      if (e.key === "Escape") { e.preventDefault(); close(); }
    });
    input.addEventListener("blur", function () { if (!busy && input.value.trim() === old) close(); });
    link.hidden = true; btn.hidden = true;
    link.insertAdjacentElement("afterend", input);
    input.focus(); input.select();
  }
  grid.addEventListener("click", function (e) {
    var btn = e.target.closest("[data-code-edit]");
    if (btn) open(btn);
  });
  try {  // after the page loaded anew: the focus back on the pencil of the row renamed
    var row = document.getElementById(sessionStorage.getItem(KEY) || "");
    sessionStorage.removeItem(KEY);
    if (row && row.querySelector("[data-code-edit]")) row.querySelector("[data-code-edit]").focus({ preventScroll: true });
  } catch (e) { /* storage blocked or the row gone: nothing to restore */ }
})();

// Pre-launch check: construct ideas from the AI, only on request
(function () {
  var box = document.querySelector("[data-ai-ideas]");
  if (!box) return;
  var btn = box.querySelector("[data-ai-ideas-go]"), list = box.querySelector("[data-ai-ideas-list]");
  var csrf = csrfToken();
  function li(html) { var e = document.createElement("li"); e.innerHTML = html; list.appendChild(e); return e; }
  var writing = box.querySelector("[data-ai-ideas-writing]");
  btn.addEventListener("click", function () {
    btn.disabled = true; btn.textContent = de_en("✨ Sucht …", "✨ Searching …");
    list.innerHTML = "";
    var stop = writing && window.aiWriting ? window.aiWriting(writing, 600) : function () {};
    var body = new FormData(); body.append("csrf_token", csrf);
    window.aiFetch(box.dataset.url, { method: "POST", body: body, credentials: "same-origin" })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (data.cancelled) return;
        if (data.error) {
          li('<span>' + esc(data.error) + '</span>' + (data.settings ? ' <a href="' + data.settings + '">' + de_en("Zu den Einstellungen", "To the settings") + '</a>' : ""))
            .classList.add("ai-idea-note");
          return;
        }
        data.ideas.forEach(function (idea) {
          var e = li('<strong>' + esc(idea.name) + '</strong><span class="small muted">' + esc(idea.why) + '</span>' +
            '<span class="ai-idea-actions"><a class="small" href="' + box.dataset.constructs + '&q=' + encodeURIComponent(idea.name) + '">'
            + de_en("In der Sammlung suchen", "Search the collection") + '</a>' +
            ' · <button type="button" class="link small" data-draft>' + de_en("Skala mit KI entwerfen", "Draft a scale with AI") + '</button></span>');
          e.querySelector("[data-draft]").addEventListener("click", function () {
            if (window.openAiDialog) window.openAiDialog(idea.name + (idea.why ? ": " + idea.why : ""));
          });
        });
      })
      .catch(function () { li('<span>' + de_en("Keine Verbindung. Bitte erneut versuchen.", "No connection. Please try again.") + '</span>').classList.add("ai-idea-note"); })
      .then(function () {
        stop(); btn.disabled = false; btn.textContent = de_en("✨ Neue Vorschläge", "✨ New suggestions");
        list.scrollIntoView({block: "nearest", behavior: (matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth")});  // the answer right under the button, in view
      });
  });
})();

// Separated section and trash: dragging something over a closed area opens it, so it can be dropped there
document.addEventListener("dragenter", function (e) {
  var area = e.target.closest && e.target.closest("details[data-area]");
  if (area && !area.open) area.open = true;
});

// Move between visible, named palette results without changing the questionnaire.
document.addEventListener("keydown", function (e) {
  if (!e.target.matches(".palette-add")) return;
  var search = document.querySelector("[data-palette-search]");
  if (e.key === "Escape") { e.preventDefault(); if (search) search.focus(); return; }
  if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
  e.preventDefault();
  var buttons = Array.prototype.filter.call(document.querySelectorAll("[data-palette-group] .palette-add"), function (b) {
    return !b.closest(".palette-row").hidden && !b.closest(".palette-group").classList.contains("is-collapsed");
  });
  var next = buttons.indexOf(e.target) + (e.key === "ArrowDown" ? 1 : -1);
  if (next < 0 && search) search.focus();
  else if (buttons[next]) buttons[next].focus();
});
