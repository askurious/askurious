// The element editor (editor/item.html, architecture review 2026-11-29, E9): the parts of the editors of the element
// types (items/<type>/editor.html), loaded only by that page after app.js, whose helpers they use (de_en, uiNum,
// rowEdges, flash ...). The code is moved unchanged from app.js. app.js took the autosave's saved state before these
// parts drew their fields; autosaveSettle() at the end takes it again, so a page that was only opened saves nothing.

// Item editor: fields that only count while a tick is set (data-needs="<name of the checkbox>"): read-only and pale
// while it is off; still sent, so their values stay (W31, as the quotas in V19)
document.querySelectorAll("[data-needs]").forEach(function (box) {
  var form = box.closest("form"), check = form && form.elements[box.dataset.needs];
  if (!check || check.disabled) return;  // not editable at all: the fields are read-only already
  function sync() {
    box.querySelectorAll("input").forEach(function (f) { f.readOnly = !check.checked; });
    box.classList.toggle("needs-off", !check.checked);
  }
  check.addEventListener("change", sync);
  sync();
});

// Item editor, holdout tasks of CBC and MaxDiff (app/holdouts.py): show as many as "Anzahl" says. The hidden
// ones are still sent; the server reads only that many.
document.querySelectorAll("[data-ho]").forEach(function (box) {
  var count = box.querySelector("[data-ho-count]");
  if (!count) return;
  function update() {
    box.querySelectorAll("[data-ho-slot]").forEach(function (slot) {
      slot.hidden = Number(slot.getAttribute("data-ho-slot")) > Number(count.value);
    });
  }
  count.addEventListener("change", update);
  update();
});

// Regex tester (JavaScript regex syntax is close to, not identical with, the server check)
document.querySelectorAll("[data-regex-test]").forEach(function (input) {
  var form = input.form, out = form.querySelector("[data-regex-result]");
  function test() {
    var pattern = form.elements.pattern.value;
    if (!input.value) { out.textContent = ""; return; }
    try {
      var ok = new RegExp("^(?:" + pattern + ")$").test(input.value);
      out.textContent = ok ? de_en("✓ passt", "✓ matches") : de_en("✗ passt nicht", "✗ does not match");
      out.style.color = ok ? "var(--ok)" : "var(--danger)";
    } catch (e) { out.textContent = de_en("Ausdruck ungültig", "Invalid expression"); out.style.color = "var(--danger)"; }
  }
  input.addEventListener("input", test);
  form.elements.pattern.addEventListener("input", test);
});

// "Sprung" (items/_item_jump.html): add and remove rules; the ticks of a rule are drawn by app.js (conditions), and the
// autosave hears the click
document.querySelectorAll("[data-jumps]").forEach(function (box) {
  var rules = box.querySelector("[data-jump-rules]"), add = box.querySelector("[data-jump-add]"), tpl = box.querySelector("[data-jump-template]");
  if (!rules || !add || !tpl) return;
  var next = rules.children.length, max = parseInt(box.dataset.jumpsMax, 10) || 20;
  function count() { add.hidden = rules.children.length >= max; }
  add.addEventListener("click", function () {
    rules.insertAdjacentHTML("beforeend", tpl.innerHTML.split("__N__").join(String(next++)));
    rules.lastElementChild.querySelector("select").focus();
    count();
  });
  rules.addEventListener("click", function (e) {
    var b = e.target.closest("[data-jump-remove]");
    if (!b) return;
    b.closest("[data-cond]").remove();
    add.focus();
    count();
  });
});

// MaxDiff editor: add, remove and move statements before saving (new ids are created here)
(function () {
  var editor = document.querySelector("[data-md-editor]");
  if (!editor) return;
  var rows = editor.querySelector("[data-md-rows]");
  var tpl = editor.querySelector("[data-md-template]");
  function renumber() {
    rows.querySelectorAll("tr").forEach(function (tr, n) { tr.querySelector(".md-num").textContent = n + 1; });
  }
  editor.addEventListener("click", function (e) {
    var b = e.target.closest("button");
    if (!b) return;
    if (b.hasAttribute("data-md-add") && tpl) {
      var box = document.createElement("tbody");  // table rows must be parsed inside a <tbody>
      box.innerHTML = tpl.innerHTML.split("__SID__").join("s" + Math.random().toString(16).slice(2, 8)).trim();
      var row = box.querySelector("tr");
      rows.appendChild(row);
      row.querySelector('input[name="md_text"]').focus();
      rowEdges(rows);
    }
    renumber();
  });
  rows.addEventListener("rows:changed", renumber);  // ↑ ↓ × and dragging (rowsChanged in app.js)
  renumber();
})();

// "Konkrete Fragen" of a Leitfrage (items/guide_question/editor.html, concept bedingungen-leitfaden): → indents a row as
// a Nachfrage of the row above, ← outdents it (the hidden probe_sub; autosave hears the button's click). The first
// row is never one. The choice "nur stellen, wenn …" draws its groups of aspects and of earlier concrete questions anew
// from the rows of the form when it is opened, so an aspect or a question typed a moment ago can be picked at once.
(function () {
  document.querySelectorAll("[data-probe-rows]").forEach(function (rows) {
    function settle() {
      Array.prototype.forEach.call(rows.children, function (tr, n) {
        var flag = tr.querySelector('input[name="probe_sub"]');
        if (!flag) return;
        if (n === 0 && flag.value === "1") flag.value = "";
        tr.classList.toggle("is-probe-sub", flag.value === "1");
        var b = tr.querySelector("[data-probe-indent]");
        if (b) b.disabled = n === 0 && flag.value !== "1";
      });
    }
    rows.addEventListener("click", function (e) {
      var b = e.target.closest("[data-probe-indent]");
      if (!b) return;
      var flag = b.closest("tr").querySelector('input[name="probe_sub"]');
      flag.value = flag.value === "1" ? "" : "1";
      settle();
      if (flag.value === "1") { var when = b.closest("tr").querySelector('input[name="probe_when"]'); if (when) when.focus(); }
    });
    rows.addEventListener("rows:changed", function () { setTimeout(settle, 0); });
    new MutationObserver(settle).observe(rows, { childList: true });
    settle();
    var form = rows.closest("form");
    function aspects() {
      var out = [];
      if (!form) return out;
      var ids = form.querySelectorAll('input[name="aspect_id"]'), labels = form.querySelectorAll('input[name="aspect_label"]');
      Array.prototype.forEach.call(ids, function (id, n) {
        var text = labels[n] ? labels[n].value.trim() : "";
        if (text) out.push([id.value, text]);
      });
      return out;
    }
    function earlier(select) {  // the concrete questions above this row (no Nachfragen), K1, K2, … (E)
      var group = select.querySelector("optgroup[data-probe-earlier]");
      if (!group) return;
      var mine = select.closest("tr"), n = 0;
      group.innerHTML = "";
      Array.prototype.some.call(rows.children, function (tr) {
        if (tr === mine) return true;
        var id = tr.querySelector('input[name="probe_id"]'), label = tr.querySelector('input[name="probe_label"]');
        var flag = tr.querySelector('input[name="probe_sub"]');
        var text = label ? label.value.trim() : "";
        if (!id || !text) return false;
        if (n && flag && flag.value === "1") return false;
        n += 1;
        var q = text.length <= 50 ? text : text.slice(0, 49).trim() + "…";
        [["yes", group.getAttribute("data-yes")], ["no", group.getAttribute("data-no")]].forEach(function (m) {
          var o = document.createElement("option");
          o.value = "p:" + id.value + ":" + m[0];
          o.textContent = m[1].replace("{n}", n).replace("{q}", q);
          group.appendChild(o);
        });
        return false;
      });
      group.hidden = !group.children.length;
    }
    function redraw(select) {
      var group = select.querySelector("optgroup[data-probe-aspects]");
      if (!group) return;
      var value = select.value;
      earlier(select);
      group.innerHTML = "";
      aspects().forEach(function (a) {
        [["absent", group.getAttribute("data-absent")], ["present", group.getAttribute("data-present")]].forEach(function (m) {
          var o = document.createElement("option");
          o.value = "a:" + a[0] + ":" + m[0];
          o.textContent = m[1].replace("{a}", a[1]);
          group.appendChild(o);
        });
      });
      group.hidden = !group.children.length;
      if (Array.prototype.some.call(select.options, function (o) { return o.value === value; })) select.value = value;
    }
    rows.addEventListener("focusin", function (e) { if (e.target.matches && e.target.matches("select[name=probe_if]")) redraw(e.target); });
    rows.addEventListener("mousedown", function (e) { if (e.target.matches && e.target.matches("select[name=probe_if]")) redraw(e.target); });
  });
})();

// Consent: fill the duration from the questionnaire estimate (upper end of the range)
document.querySelectorAll("[data-duration-estimate]").forEach(function (btn) {
  btn.addEventListener("click", function () {
    var input = btn.closest(".duration-field").querySelector("[data-duration-input]");
    input.value = btn.dataset.durationEstimate;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    btn.textContent = "✓ " + de_en(btn.dataset.durationEstimate + " Minuten übernommen", btn.dataset.durationEstimate + " minutes applied");
  });
});

// Likert editor: choosing an answer scale or number of points fills in the standard labels;
// editing a label afterwards switches the scale to "custom". With "nur Endpunkte verbalisiert" the steps
// in between stay empty and locked, so no wording is suggested for them.
(function () {
  var list = document.querySelector("[data-scale-labels]");
  var anchors = document.querySelector("[data-anchor-select]");
  var points = document.querySelector("[data-points-select]");
  var labeling = document.querySelector("[data-labeling-select]");
  if (!list || !anchors || !points) return;
  var presets = JSON.parse(list.dataset.presets);
  var anchored = list.dataset.anchored === "1";  // a construct without an answer scale gets no preset wording
  function resize(old, n) {  // own labels: ends stay, steps in between kept from the front or added empty
    if (old.length < 2) return (old.concat(new Array(n).fill(""))).slice(0, n);
    var middle = old.slice(1, -1).concat(new Array(n).fill("")).slice(0, Math.max(n - 2, 0));
    return [old[0]].concat(middle, [old[old.length - 1]]).slice(0, n);
  }
  function endsOnly() { return labeling && labeling.value === "endpoints"; }
  function draw(labels) {
    var ends = endsOnly();
    list.innerHTML = "";
    labels.forEach(function (l, i) {
      var li = document.createElement("li"), input = document.createElement("input");
      var middle = i > 0 && i < labels.length - 1;
      input.name = "label"; input.value = ends && middle ? "" : l;
      input.setAttribute("aria-label", de_en("Beschriftung Stufe ", "Label of point ") + (i + 1));
      if (ends && middle) {
        input.readOnly = true; input.className = "dimmed"; input.placeholder = de_en("ohne Beschriftung", "no label");
        input.title = de_en("Bei „nur Endpunkte verbalisiert“ bleiben die Stufen dazwischen ohne Beschriftung",
                            "With “only end points labelled” the points in between stay without a label");
      }
      li.appendChild(input); list.appendChild(li);
    });
  }
  function current() { return Array.prototype.map.call(list.querySelectorAll("input"), function (i) { return i.value; }); }
  function fill() {
    anchored = true;
    var key = anchors.value === "custom" ? null : anchors.value;
    var n = parseInt(points.value, 10);
    var old = current();
    // a preset refills; own labels ("custom") are never overwritten, only resized
    var labels = key ? presets[key][n] : (old.length === n ? old : resize(old, n));
    draw(labels);
  }
  anchors.addEventListener("change", fill);
  points.addEventListener("change", fill);
  if (labeling) labeling.addEventListener("change", function () {
    var labels = current(), key = anchors.value === "custom" ? null : anchors.value;
    if (!endsOnly() && key && anchored) {  // back to all steps: empty steps in between take the answer scale's wording
      var preset = presets[key][labels.length] || [];
      labels = labels.map(function (l, i) { return l || (i > 0 && i < labels.length - 1 ? preset[i] || "" : l); });
    }
    draw(labels);
  });
  list.addEventListener("input", function () { anchors.value = "custom"; });
})();

// Side-by-side matrix editor (items/side_by_side/editor.html): per column card, the fields of its kind of answer;
// an answer scale or a number of answers fills in the standard labels (single choice) or resizes own labels.
document.querySelectorAll("[data-sbs-col-editor]").forEach(function (card) {
  var box = card.closest("[data-sbs-presets]");
  var presets = box ? JSON.parse(box.dataset.sbsPresets || "{}") : {};
  var kindSel = card.querySelector("[data-col-kind]"), points = card.querySelector("[data-col-points]");
  var anchors = card.querySelector("[data-col-anchors]"), labeling = card.querySelector("[data-col-labeling]");
  var list = card.querySelector("[data-col-labels]");
  function kind() { return kindSel ? kindSel.value : "single"; }
  function show() {
    var k = kind();
    card.dataset.kind = k;
    card.querySelectorAll("[data-for-kinds]").forEach(function (el) {
      el.hidden = el.dataset.forKinds.split(" ").indexOf(k) < 0;
    });
    if (points) points.querySelectorAll("[data-list-only]").forEach(function (o) { o.disabled = k === "single"; });
  }
  function current() { return Array.prototype.map.call(list.querySelectorAll("input"), function (i) { return i.value; }); }
  function resize(old, n) {
    if (old.length < 2) return (old.concat(new Array(n).fill(""))).slice(0, n);
    var middle = old.slice(1, -1).concat(new Array(n).fill("")).slice(0, Math.max(n - 2, 0));
    return [old[0]].concat(middle, [old[old.length - 1]]).slice(0, n);
  }
  function draw(labels) {
    var ends = kind() === "single" && labeling && labeling.value === "endpoints";
    list.innerHTML = "";
    labels.forEach(function (l, i) {
      var li = document.createElement("li"), input = document.createElement("input");
      var middle = i > 0 && i < labels.length - 1;
      input.name = list.dataset.name; input.value = ends && middle ? "" : l;
      input.setAttribute("aria-label", de_en("Antwort ", "Answer ") + (i + 1));
      if (ends && middle) { input.readOnly = true; input.className = "dimmed"; input.placeholder = de_en("ohne Beschriftung", "no label"); }
      li.appendChild(input); list.appendChild(li);
    });
  }
  function fill() {
    if (!list || !points) return;
    var n = parseInt(points.value, 10), key = kind() === "single" && anchors && anchors.value !== "custom" ? anchors.value : null;
    if (kind() === "single" && n > 10) { n = 10; points.value = "10"; }
    var old = current();
    draw(key && presets[key] && presets[key][n] ? presets[key][n] : (old.length === n ? old : resize(old, n)));
  }
  if (kindSel) kindSel.addEventListener("change", function () { show(); fill(); });
  if (points) points.addEventListener("change", fill);
  if (anchors) anchors.addEventListener("change", fill);
  if (labeling) labeling.addEventListener("change", fill);
  if (list) list.addEventListener("input", function () { if (anchors) anchors.value = "custom"; });
  show();
  if (list && !list.querySelector("input")) fill();
});

// Mark an image (editor): all marks so far drawn semi-transparently over the image
document.querySelectorAll("[data-mark-pool]").forEach(function (box) {
  var data = JSON.parse(box.dataset.markPool), img = box.querySelector("img"), canvas = box.querySelector("canvas");
  function draw() {
    var w = img.clientWidth, h = img.clientHeight, dpr = window.devicePixelRatio || 1;
    canvas.width = w * dpr; canvas.height = h * dpr;
    var g = canvas.getContext("2d");
    g.scale(dpr, dpr);
    g.globalAlpha = Math.max(0.08, Math.min(0.5, 6 / Math.sqrt(data.marks.length + 1)));
    g.fillStyle = g.strokeStyle = data.color || "#ffd400";
    g.lineCap = g.lineJoin = "round";
    g.lineWidth = w * 0.03;
    data.marks.forEach(function (m) {
      g.beginPath();
      if (data.mode === "lines") { m.forEach(function (p, i) { g[i ? "lineTo" : "moveTo"](p[0] * w, p[1] * h); }); g.stroke(); }
      else { g.arc(m[0] * w, m[1] * h, w * 0.018, 0, Math.PI * 2); g.fill(); }
    });
  }
  if (img.complete && img.naturalWidth) draw(); else img.addEventListener("load", draw);
  window.addEventListener("resize", draw);
});

// Mark an image, hot spot (editor, items/image_mark.py): every row of the areas is a rectangle over the image (its hidden
// field area_box holds "x,y,w,h" relative to the image). A drag on the image draws a rectangle: it goes to the row whose
// "neu ziehen" was pressed, else to the first row without one, else to a new row ("+" of the row list). A click on a
// rectangle puts the cursor into its label. Changes report "change" on the field, so autosave saves them.
document.querySelectorAll("[data-hot-editor]").forEach(function (box) {
  var stage = box.querySelector("[data-hot-edit-stage]"), rows = box.querySelector("[data-hot-rows]");
  if (!rows) return;
  var target = null, fixed = !stage || stage.hasAttribute("data-fixed");
  function field(tr) { return tr.querySelector('input[name="area_box"]'); }
  function parse(v) {
    var b = (v || "").split(",").map(parseFloat);
    return b.length === 4 && !b.some(isNaN) ? b : null;
  }
  function pct(v) { return uiNum(v * 100, 0); }
  function draw() {
    if (stage) Array.prototype.slice.call(stage.querySelectorAll(".hot-edit-area")).forEach(function (el) { el.remove(); });
    Array.prototype.forEach.call(rows.children, function (tr) {
      var f = field(tr), b = f && parse(f.value), where = tr.querySelector("[data-hot-where]");
      var label = tr.querySelector('input[name="area_label"]'), code = tr.querySelector('input[name="area_code"]');
      tr.classList.toggle("hot-target", tr === target);
      if (where) where.textContent = b ? pct(b[0]) + "–" + pct(b[0] + b[2]) + de_en(" % von links, ", " % from the left, ")
        + pct(b[1]) + "–" + pct(b[1] + b[3]) + de_en(" % von oben", " % from the top") : de_en("noch keins", "none yet");
      // the four numbers follow the rectangle, except the one being typed into (X22)
      Array.prototype.forEach.call(tr.querySelectorAll("[data-hot-num]"), function (input) {
        if (input === document.activeElement) return;
        input.value = b ? Math.round(b[+input.getAttribute("data-hot-num")] * 100) : "";
      });
      if (!b || !stage) return;
      var el = document.createElement("div");
      el.className = "hot-edit-area" + (tr === target ? " is-target" : "");
      el.style.left = b[0] * 100 + "%"; el.style.top = b[1] * 100 + "%";
      el.style.width = b[2] * 100 + "%"; el.style.height = b[3] * 100 + "%";
      var name = document.createElement("span");
      name.textContent = (code && (code.value || code.placeholder)) + (label && (label.value || label.placeholder) ? " · " + (label.value || label.placeholder) : "");
      el.appendChild(name);
      el.addEventListener("pointerdown", function (e) { e.stopPropagation(); });
      el.addEventListener("click", function () { if (label) label.focus(); });
      stage.appendChild(el);
    });
  }
  function rowFor() {
    if (target && target.parentNode === rows) return target;
    var free = Array.prototype.filter.call(rows.children, function (tr) { var f = field(tr); return f && !parse(f.value); })[0];
    if (free) return free;
    var add = rows.closest("table").nextElementSibling;
    if (add && add.classList.contains("row-add") && !add.disabled) { add.click(); return rows.lastElementChild; }
    return null;
  }
  rows.addEventListener("click", function (e) {
    var b = e.target.closest("[data-hot-redraw]");
    if (!b) return;
    var tr = b.closest("tr");
    target = target === tr ? null : tr;
    draw();
  });
  // the rectangle typed as four numbers (% left, top, width, height): written into area_box once all four make one of
  // at least 1 % (as the server keeps it); "change" on area_box saves it (autosave)
  rows.addEventListener("change", function (e) {
    if (!e.target.matches || !e.target.matches("[data-hot-num]")) return;
    var tr = e.target.closest("tr"), f = field(tr);
    var v = Array.prototype.map.call(tr.querySelectorAll("[data-hot-num]"), function (input) {
      return Math.min(Math.max(parseFloat(String(input.value).replace(",", ".")), 0), 100) / 100;
    });
    if (v.some(isNaN) || v[2] < 0.01 || v[3] < 0.01) return;
    v[2] = Math.min(v[2], 1 - v[0]); v[3] = Math.min(v[3], 1 - v[1]);
    f.value = v.map(function (x) { return Math.round(x * 10000) / 10000; }).join(",");
    draw();
  });
  rows.addEventListener("input", draw);
  rows.addEventListener("rows:changed", draw);
  new MutationObserver(draw).observe(rows, { childList: true });
  if (stage && !fixed) {
    var start = null, ghost = null;
    function at(e) {
      var r = stage.getBoundingClientRect();
      return [Math.min(Math.max((e.clientX - r.left) / r.width, 0), 1), Math.min(Math.max((e.clientY - r.top) / r.height, 0), 1)];
    }
    function rect(a, b) { return [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.abs(a[0] - b[0]), Math.abs(a[1] - b[1])]; }
    stage.addEventListener("pointerdown", function (e) {
      if (e.button !== 0) return;
      e.preventDefault();
      start = at(e);
      ghost = document.createElement("div");
      ghost.className = "hot-edit-area is-ghost";
      stage.appendChild(ghost);
      stage.setPointerCapture(e.pointerId);
    });
    stage.addEventListener("pointermove", function (e) {
      if (!start) return;
      var b = rect(start, at(e));
      ghost.style.left = b[0] * 100 + "%"; ghost.style.top = b[1] * 100 + "%";
      ghost.style.width = b[2] * 100 + "%"; ghost.style.height = b[3] * 100 + "%";
    });
    function end(e) {
      if (!start) return;
      var b = rect(start, at(e));
      start = null;
      if (ghost) ghost.remove();
      if (b[2] < 0.01 || b[3] < 0.01) return;  // a click, no rectangle (the server keeps none under 1 %)
      var tr = rowFor();
      if (!tr) return;
      var f = field(tr);
      f.value = b.map(function (v) { return Math.round(v * 10000) / 10000; }).join(",");
      target = null;
      draw();
      f.dispatchEvent(new Event("change", { bubbles: true }));
      var label = tr.querySelector('input[name="area_label"]');
      if (label && !label.value) label.focus();
    }
    stage.addEventListener("pointerup", end);
    stage.addEventListener("pointercancel", function () { start = null; if (ghost) ghost.remove(); });
  }
  draw();
});

// Slider editor: a preset fills from/to/step/unit
document.querySelectorAll("[data-slider-preset]").forEach(function (sel) {
  sel.addEventListener("change", function () {
    if (!sel.value) return;
    var p = sel.value.split("|"), form = sel.form;
    form.querySelector("[name=min]").value = p[0];
    form.querySelector("[name=max]").value = p[1];
    form.querySelector("[name=step]").value = p[2];
    var f = form.querySelector("[name=format]");
    f.value = p[3]; f.dispatchEvent(new Event("change"));
    sel.value = "";
  });
});

// Conjoint and MaxDiff editor: tasks or sets needed for a planned sample (the sample size rule solved the other
// way round, as tasks_needed() in conjoint_design.py and sets_needed() in maxdiff_design.py)
document.querySelectorAll("[data-cj-reverse]").forEach(function (box) {
  var input = box.querySelector("[data-cj-reverse-n]"), levels = parseInt(box.dataset.levels, 10);
  var targets = box.dataset.targets.split(","), max = parseInt(box.dataset.max, 10), long = parseInt(box.dataset.long, 10);
  input.addEventListener("input", function () {
    var n = parseInt(input.value, 10);
    box.querySelectorAll("tr[data-alts]").forEach(function (row) {
      var alts = parseInt(row.dataset.alts, 10), cells = row.querySelectorAll("td");
      targets.forEach(function (target, k) {
        var t = n > 0 ? Math.max(1, Math.ceil(target * levels / (n * alts))) : null, cell = cells[k + 1];
        cell.textContent = t === null ? "–" : t > max ? de_en("über ", "over ") + max : t;
        cell.className = t > max ? "cj-over" : t > long ? "cj-long" : "";
      });
    });
  });
});

// A video or audio file of a stimulus (items/stimulus.py, editor.item_media_upload), sent in pieces of data-chunk
// bytes so that no request is larger than a page may be. Before sending, the browser opens the file: its length and
// whether it has a picture (video) go with the last piece; a file this browser cannot open is still sent (the server
// checks its first bytes), with a warning. At the end the page is drawn anew with the file.
document.addEventListener("change", function (e) {
  var pick = e.target, url = pick.dataset && pick.dataset.mediaUpload;
  if (!url || !pick.files || !pick.files[0]) return;
  var file = pick.files[0], chunk = parseInt(pick.dataset.chunk, 10), most = parseFloat(pick.dataset.max) * 1048576;
  var status = pick.closest(".media-file").querySelector("[data-media-status]");
  var upload = Array.prototype.map.call(crypto.getRandomValues(new Uint8Array(16)), function (b) {
    return ("0" + b.toString(16)).slice(-2); }).join("");
  function say(text, bad) { status.textContent = text; status.classList.toggle("finding-warning", !!bad); }
  if (file.size > most) {
    say(de_en("Die Datei ist größer als {mb} MB. Bitte verkleinern (z. B. HandBrake, 720p).",
              "The file is larger than {mb} MB. Please make it smaller (e.g. HandBrake, 720p).").replace("{mb}", pick.dataset.max), true);
    pick.value = "";
    return;
  }
  function probe() {
    return new Promise(function (done) {
      var el = document.createElement(file.type.indexOf("audio") === 0 ? "audio" : "video"), src = URL.createObjectURL(file);
      var finish = function (meta) { URL.revokeObjectURL(src); done(meta); };
      el.preload = "metadata";
      el.onloadedmetadata = function () {
        var kind = el.videoWidth ? "video" : "audio";
        if (isFinite(el.duration)) { finish({ seconds: el.duration, kind: kind }); return; }
        // a WebM straight from a recorder names no length: seeking far past the end makes the browser find it
        el.ondurationchange = function () {
          if (isFinite(el.duration)) { el.ondurationchange = null; finish({ seconds: el.duration, kind: kind }); }
        };
        el.currentTime = 1e101;
      };
      el.onerror = function () { finish(null); };
      el.src = src;
    });
  }
  pick.disabled = true;
  probe().then(function (meta) {
    var n = Math.max(1, Math.ceil(file.size / chunk)), warned = !meta;
    function send(i) {
      var body = new FormData();
      body.append("csrf_token", csrfToken());
      body.append("upload", upload);
      body.append("index", i);
      body.append("key", pick.dataset.key || "");
      body.append("file", file.slice(i * chunk, (i + 1) * chunk), file.name);
      if (i === n - 1) {
        body.append("last", "1");
        if (meta) { body.append("seconds", meta.seconds); body.append("kind", meta.kind); }
      }
      say(de_en("Wird hochgeladen … {p} %", "Uploading … {p}%").replace("{p}", Math.round(100 * i / n)));
      return fetch(url, { method: "POST", body: body, credentials: "same-origin" })
        .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || r.status); return j; }); })
        .then(function () { return i + 1 < n ? send(i + 1) : null; });
    }
    send(0).then(function () {
      say(warned ? de_en("Hochgeladen. Achtung: Dieser Browser kann die Datei nicht abspielen; bitte in anderen Browsern prüfen.",
                         "Uploaded. Note: this browser cannot play the file; please check in other browsers.")
                 : de_en("Hochgeladen.", "Uploaded."), warned);
      setTimeout(function () { window.location.reload(); }, warned ? 2500 : 300);
    }).catch(function (err) {
      say(err.message || de_en("Hochladen fehlgeschlagen.", "Upload failed."), true);
      pick.disabled = false;
      pick.value = "";
    });
  });
});

// A CSV file read into a text field (data-table-file = id of the field; the table of a drill-down): UTF-8, else
// Windows-1252 as Excel writes it on German systems; the field then reports a change, so the editor saves it.
document.addEventListener("change", function (e) {
  var pick = e.target, id = pick.dataset && pick.dataset.tableFile;
  if (!id || !pick.files || !pick.files[0]) return;
  var field = document.getElementById(id);
  pick.files[0].arrayBuffer().then(function (buf) {
    var text;
    try { text = new TextDecoder("utf-8", { fatal: true }).decode(buf); }
    catch (err) { text = new TextDecoder("windows-1252").decode(buf); }
    field.value = text.replace(/^\ufeff/, "");
    field.dispatchEvent(new Event("change", { bubbles: true }));
  });
});

// Editors with tabs (ItemType.editor_tabs, e.g. conjoint: content, design, display & images) over one form
// and the panels below it
(function () {
  var bar = document.querySelector("[data-cj-tabs]");
  if (!bar) return;
  var key = "cj-tab:" + bar.dataset.item;
  var tabs = Array.prototype.map.call(bar.querySelectorAll("[data-tab]"), function (b) { return b.dataset.tab; });
  var anchors = { design: "design", images: "display", bilder: "display" };  // e.g. after "Versuchsplan erzeugen"
  function show(tab) {
    document.querySelectorAll("[data-cj-tab]").forEach(function (el) { el.hidden = el.dataset.cjTab !== tab; });
    bar.querySelectorAll("[data-tab]").forEach(function (b) {
      b.setAttribute("aria-selected", b.dataset.tab === tab ? "true" : "false");
      b.tabIndex = b.dataset.tab === tab ? 0 : -1;  // one tab stop for the row, arrows inside (WCAG 2.1.1, UI audit R76)
    });
    document.querySelectorAll("[data-cj-tab]").forEach(function (el) { el.setAttribute("role", "tabpanel"); });
    try { sessionStorage.setItem(key, tab); } catch (e) { /* ignore */ }
  }
  bar.addEventListener("keydown", function (e) {
    var d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!d) return;
    var buttons = Array.prototype.slice.call(bar.querySelectorAll("[data-tab]"));
    var i = buttons.indexOf(document.activeElement);
    if (i < 0) return;
    var next = buttons[(i + d + buttons.length) % buttons.length];
    show(next.dataset.tab); next.focus(); e.preventDefault();
  });
  bar.addEventListener("click", function (e) {
    var b = e.target.closest("[data-tab]");
    if (b) { show(b.dataset.tab); history.replaceState(null, "", "#tab-" + b.dataset.tab); }
  });
  // a field with an error in a hidden tab: show that tab, so the browser can point at it
  document.addEventListener("invalid", function (e) {
    var holder = e.target.closest && e.target.closest("[data-cj-tab]");
    if (holder && holder.hidden) show(holder.dataset.cjTab);
  }, true);
  var hash = location.hash.replace("#", ""), start = null;
  if (hash.indexOf("tab-") === 0 && tabs.indexOf(hash.slice(4)) >= 0) start = hash.slice(4);
  else if (anchors[hash]) start = anchors[hash];
  if (!start) { try { start = sessionStorage.getItem(key); } catch (e) { /* ignore */ } }
  show(tabs.indexOf(start) >= 0 ? start : "content");
  // a link to "#tab-…" on the same page (the empty preview, W39): that tab, without loading the page anew
  window.addEventListener("hashchange", function () {
    var h = location.hash.replace("#", "");
    if (h.indexOf("tab-") === 0 && tabs.indexOf(h.slice(4)) >= 0) { show(h.slice(4)); bar.scrollIntoView({ block: "nearest" }); }
  });
})();

// Personal code (items/personal_code/editor.html): how likely participants share a code, live for the ticked parts
// and a sample size on a logarithmic slider (10 to 50,000). Same estimate as collision() in
// app/items/personal_code.py: codes grouped by their probability in bins of 1/100 of a decade, the parts independent.
function sgicCollision(partShares, n) {
  var bins = {0: [1, 1]};
  partShares.forEach(function (shares) {
    var out = {};
    Object.keys(bins).forEach(function (k) {
      var c = bins[k][0], m = bins[k][1], p = m / c;
      shares.forEach(function (q) {
        var b = Math.round(Math.log10(p * q) * 100), o = out[b] || (out[b] = [0, 0]);
        o[0] += c; o[1] += m * q;
      });
    });
    bins = out;
  });
  var q2 = 0, shared = 0;
  Object.keys(bins).forEach(function (k) {
    var c = bins[k][0], m = bins[k][1];
    q2 += m * m / c;
    if (n > 1) shared += m * -Math.expm1((n - 1) * Math.log1p(-m / c));
  });
  return {any: -Math.expm1(-n * (n - 1) / 2 * q2), shared: shared, pair: q2};
}
(function () {
  var box = document.querySelector("[data-sgic-collision]");
  if (!box) return;
  var form = box.closest("form") || document, all = JSON.parse(box.getAttribute("data-shares"));
  var sizes = JSON.parse(box.getAttribute("data-sizes"));
  var range = box.querySelector("[data-sgic-range]"), out = box.querySelector("[data-sgic-n]");
  var result = box.querySelector("[data-sgic-result]");
  var locale = document.documentElement.lang === "en" ? "en-GB" : "de-DE";
  function count(x) { return Math.round(x).toLocaleString(locale); }
  function share(x) {  // Preserve the first significant digits of small shares.
    if (x <= 0) return uiPercent(0);
    if (x >= 0.01) return uiPercent(x);
    var places = Math.min(6, Math.max(1, 1 - Math.floor(Math.log10(x * 100))));
    return uiNum(x * 100, places) + de_en(" %", "%");
  }
  function update() {
    var n = Math.max(10, Math.min(50000, Math.round(Math.pow(10, range.value / 100))));
    out.textContent = count(n);
    var keys = Array.prototype.filter.call(form.querySelectorAll("input[name=part]"), function (c) { return c.checked && all[c.value]; })
      .map(function (c) { return c.value; });
    result.textContent = "";
    if (!keys.length) return;
    var r = sgicCollision(keys.map(function (k) { return all[k]; }), n), people = r.shared * n;
    var universe = keys.reduce(function (u, k) { return u * sizes[k]; }, 1);
    [de_en("Mögliche Codes: ", "Possible codes: ") + count(universe) + " (" + keys.map(function (k) { return sizes[k]; }).join(" × ")
       + de_en("); wirksam etwa ", "); in effect about ") + count(1 / r.pair)
       + de_en(", weil nicht alle Antworten gleich häufig sind", ", as not all answers are equally common"),
     de_en("Stichprobe: ", "Sample: ") + count(n) + de_en(" Teilnehmende", " participants"),
     de_en("Wahrscheinlichkeit, dass mindestens zwei denselben Code haben: ",
           "Chance that at least two share a code: ") + share(r.any),
     de_en("Erwartet teilen ", "Expected to share their code: ") + share(r.shared)
       + de_en(" ihren Code mit jemandem (etwa ", " (about ") + uiNum(people, people < 10 ? 1 : 0)
       + de_en(" Personen); deren Wellen lassen sich nicht eindeutig verknüpfen.", " people); their waves cannot be linked unambiguously.")
    ].forEach(function (line) { var li = document.createElement("li"); li.textContent = line; result.appendChild(li); });
  }
  range.addEventListener("input", update);
  form.addEventListener("change", function (e) { if (e.target.name === "part") update(); });
  update();
})();

// Statements of a Likert matrix pasted as a list (user test 2026-10-27, point 7): the same rules as
// app/item_paste.py, here for the preview "n Aussagen erkannt"; "Übernehmen" sends the box once and the page
// loads with the new rows. Pasted into the field of one statement, the text stays in the list itself (below).
(function () {
  var box = document.querySelector("[data-stmt-paste]");
  if (!box && !document.querySelector('input[name="stmt_text"]')) return;
  var NUMBER = /^\(?(\d{1,3}|[a-zA-Z])[.):]\s+|^(\d{1,3})\s+(?=\S)/, REVERSED = /\s*\((?:R|r|-|−|umgepolt|reversed|rev\.?)\)\s*$/;
  var CODE = /^[A-Za-z][A-Za-z0-9_]{0,31}$/, END = /[.!?…:"“”»«)]$/;
  function numbered(line) {
    var m = NUMBER.exec(line);
    return m ? [line.slice(m[0].length).trim(), true] : [line, false];
  }
  function parse(text) {
    var raw = text.replace(/\r\n?/g, "\n").split("\n"), tab = raw.some(function (l) { return l.indexOf("\t") >= 0; });
    var rows = raw.map(function (line) {
      line = line.trim();
      if (!line) return null;
      var code = "", cells = (tab ? line.split("\t") : [line]).map(function (c) { return c.trim(); }).filter(Boolean);
      if (cells.length > 1 && CODE.test(cells[0])) { code = cells[0]; line = cells.slice(1).join(" "); }
      else if (cells.length > 1) line = cells.join(" ");
      else if (line.indexOf(";") > 0) {
        var first = line.slice(0, line.indexOf(";")).trim(), rest = line.slice(line.indexOf(";") + 1).trim();
        if (CODE.test(first) && rest) { code = first; line = rest; }
      }
      return [code, line.replace(/\s+/g, " ")];
    });
    var hasNumbers = rows.filter(function (r) { return r && numbered(r[1])[1]; }).length >= 2, out = [], open = false;
    var started = !hasNumbers;  // with numbers, what comes before the first one is a heading
    rows.forEach(function (r) {
      if (!r) { open = false; return; }
      var n = hasNumbers ? numbered(r[1]) : [r[1], false], line = n[0];
      started = started || n[1];
      if (!started || !line) return;
      var last = out[out.length - 1];
      var joins = open && last && !r[0] && !n[1] && (hasNumbers || (!END.test(last[1]) && line[0] === line[0].toLowerCase() && line[0] !== line[0].toUpperCase()));
      if (joins) {
        if (/-$/.test(last[1])) last[1] = (line[0] === line[0].toLowerCase() ? last[1].slice(0, -1) : last[1]) + line;
        else last[1] += " " + line;
      } else out.push([r[0], line]);
      open = true;
    });
    return out.slice(0, 100).map(function (s) {
      return { code: s[0], text: s[1].replace(REVERSED, "").trim(), reverse: REVERSED.test(s[1]) };
    }).filter(function (s) { return s.text; });
  }
  // the box of the Likert editor (the slider has none, only the fields)
  if (box) (function () {
  var area = box.querySelector("[data-stmt-paste-box]"), value = box.querySelector("[data-stmt-paste-value]");
  var preview = box.querySelector("[data-stmt-paste-preview]"), list = box.querySelector("[data-stmt-paste-list]");
  function show() {
    var found = parse(area.value);
    preview.hidden = !found.length;
    box.querySelector("[data-stmt-paste-count]").textContent = found.length === 1 ? de_en("1 Aussage erkannt", "1 statement found")
      : de_en(found.length + " Aussagen erkannt", found.length + " statements found");
    list.innerHTML = "";
    found.forEach(function (s) {
      var li = document.createElement("li");
      li.textContent = (s.code ? s.code + ": " : "") + s.text + (s.reverse ? de_en(" (umgepolt)", " (reversed)") : "");
      list.appendChild(li);
    });
  }
  area.addEventListener("input", function (e) { e.stopPropagation(); show(); });
  area.addEventListener("change", function (e) { e.stopPropagation(); });
  area.addEventListener("focusout", function (e) { e.stopPropagation(); });
  box.querySelector("[data-stmt-paste-take]").addEventListener("click", function (e) {
    e.stopPropagation();
    if (!parse(area.value).length) return;
    value.value = area.value;
    value.dispatchEvent(new Event("change", { bubbles: true }));
  });
  })();
  // Pasted into the field of one statement, the text stays where it was pasted (user feedback 2026-11-05: before,
  // several lines went into the box above, and the field stayed empty). One statement, also one broken over lines
  // in a PDF, goes into the field as one line; several fill this row and the next empty rows of the list, with new
  // rows from "+" where needed. A number at the start is dropped, "(R)" ticks "umgepolt", a variable name before
  // a tab or ";" goes into the column Variable while that one is empty.
  function fill(tr, s, field, whole) {
    if (whole) field.value = s.text;
    else field.setRangeText(s.text, field.selectionStart, field.selectionEnd, "end");
    var code = tr.querySelector('input[name="stmt_code"]'), rev = tr.querySelector('input[name="stmt_reverse"]');
    if (s.code && code && !code.readOnly && !code.value.trim()) code.value = s.code;
    if (s.reverse && rev && !rev.disabled) rev.checked = true;
    [field, code, rev].forEach(function (el) {
      if (!el) return;
      el.dispatchEvent(new Event("input", { bubbles: true }));
      el.dispatchEvent(new Event("change", { bubbles: true }));
    });
  }
  document.addEventListener("paste", function (e) {
    var field = e.target.closest && e.target.closest('input[name="stmt_text"]');
    if (!field || !e.clipboardData) return;
    var text = e.clipboardData.getData("text");
    if (text.replace(/\r/g, "").trim().indexOf("\n") < 0 && text.indexOf("\t") < 0) return;  // the browser pastes it
    var found = parse(text);
    if (!found.length) return;
    e.preventDefault();
    var tr = field.closest("tr"), rows = tr && tr.parentNode;
    fill(tr, found[0], field, false);
    var table = rows && rows.closest("table"), add = null;  // "+" right after the table or after its scroll box
    [table, table && table.closest(".table-scroll")].forEach(function (el) {
      var b = el && el.nextElementSibling;
      if (!add && b && b.matches(".row-add")) add = b;
    });
    var next = tr;
    found.slice(1).forEach(function (s) {
      do { next = next && next.nextElementSibling; }
      while (next && (!next.querySelector('input[name="stmt_text"]') || next.querySelector('input[name="stmt_text"]').value.trim()));
      if (!next && add && !add.disabled) { add.click(); next = rows.lastElementChild; }
      var f = next && next.querySelector('input[name="stmt_text"]');
      if (f && !f.value.trim()) fill(next, s, f, true);
    });
    field.focus();
  });
})();

// "Aussagen kopieren" beside the list (user feedback 2026-12-19): the texts as they stand in the fields, one per line,
// reversed ones with "(R)", which "Aussagen einfügen" reads again. Without the variable names: the list is for the
// appendix of a paper, and a name is free only once in a survey.
document.addEventListener("click", function (e) {
  var b = e.target.closest && e.target.closest("[data-stmt-copy]");
  if (!b) return;
  var word = b.querySelector("[data-stmt-copy-word]"), lines = [];
  if (b.dataset.label === undefined) b.dataset.label = word.textContent;
  function shown(text, ms) {
    word.textContent = text;
    say(text);
    clearTimeout(b.copyTimer);
    b.copyTimer = setTimeout(function () { word.textContent = b.dataset.label; }, ms);
  }
  b.parentNode.querySelectorAll("tbody tr").forEach(function (tr) {
    var field = tr.querySelector('input[name="stmt_text"]'), rev = tr.querySelector('input[name="stmt_reverse"]');
    var text = field ? field.value.trim() : "";
    if (text) lines.push(text + (rev && rev.checked ? " (R)" : ""));
  });
  if (!lines.length) return shown(de_en("Noch keine Aussage", "No statement yet"), 4000);
  copyText(lines.join("\n")).then(function () {
    shown(lines.length === 1 ? de_en("1 Aussage kopiert ✓", "1 statement copied ✓")
      : de_en(lines.length + " Aussagen kopiert ✓", lines.length + " statements copied ✓"), 2000);
  }, function () { shown(de_en("Kopieren nicht möglich", "Copying not possible"), 4000); });
});

// "Items aus den Konstrukten übernehmen": the list filtered as one types (user test 2026-10-27, point 8)
(function () {
  var box = document.querySelector("[data-take-construct]");
  if (!box) return;
  var search = box.querySelector("[data-take-search]");
  function quiet(e) { e.stopPropagation(); }  // not a change of the element's form
  ["input", "change", "focusout"].forEach(function (t) { search.addEventListener(t, quiet); });
  search.addEventListener("keydown", function (e) { if (e.key === "Enter") e.preventDefault(); });  // never sends the element
  search.addEventListener("input", function () {
    var q = search.value.trim().toLowerCase();
    box.querySelectorAll("[data-take-row]").forEach(function (row) { row.hidden = q && row.dataset.search.indexOf(q) < 0; });
  });
})();

// An example in a hint can be selected and copied: a click on a hint inside a label (also the one that ends a
// selection) does not move into the field. "übernehmen" beside the example of the question text puts it into the
// empty field, also into the formatted one (richtext.js). User test 2026-10-27, point 11.
document.addEventListener("click", function (e) {
  var hint = e.target.closest && e.target.closest("label .hint");
  var control = hint && hint.closest("label").control;  // a tick or a choice still answers a click on its hint
  if (hint && !(control && /^(checkbox|radio)$/.test(control.type)) && !e.target.closest("a, button, input, select, textarea, [data-term]")) e.preventDefault();
  var take = e.target.closest && e.target.closest("[data-take-example]");
  if (!take) return;
  var area = document.getElementById(take.dataset.for);
  if (!area || area.value.trim()) return;
  area.value = take.dataset.takeExample;
  if (area.richText && area.richText.refresh) area.richText.refresh();
  area.dispatchEvent(new Event("input", { bubbles: true }));
  area.dispatchEvent(new Event("change", { bubbles: true }));
  take.hidden = true;
});

// AI help at the fields of one question (app/ai_fields.py, routes editor.ai_field and
// ai_field_apply, the buttons [data-ai-field] of templates/editor/item.html and the element types' editors).
// "Formulieren" at the question text: what the question should capture, then three wordings as radio buttons,
// "Einsetzen" replaces the question text. "Vorschlagen" at the answer options or statements: rows to tick (ticked at
// first), "n anhängen" appends them, "Weitere" asks for more without repeating what is shown. A keyword that names a
// construct shows the construct with "Aus den Konstrukten einfügen" before any AI call. Nothing changes before the
// take-over; that is one step for "Rückgängig", and the page loads anew with it.
(function () {
  var conf = document.querySelector("[data-ai-fields]");
  if (!conf || !window.HTMLDialogElement || !window.aiFetch) return;
  var form = document.querySelector("form.item-editor");
  var TEXT = {
    question: { title: de_en("Fragetext formulieren", "Suggest a wording of the question text"),
                ask: de_en("Was soll die Frage erfassen?", "What should the question capture?"),
                go: de_en("Formulieren", "Suggest wording"),
                busy: de_en("Wird formuliert … (bis zu 1 Minute)", "Wording … (up to 1 minute)") },
    options: { title: de_en("Antwortoptionen vorschlagen", "Suggest answer options"), ask: "",
               go: de_en("Vorschlagen", "Suggest"),
               busy: de_en("Wird vorgeschlagen … (bis zu 1 Minute)", "Suggesting … (up to 1 minute)") },
    statements: { title: de_en("Aussagen vorschlagen", "Suggest statements"),
                  ask: de_en("Was sollen die Aussagen messen?", "What should the statements measure?"),
                  go: de_en("Vorschlagen", "Suggest"),
                  busy: de_en("Wird vorgeschlagen … (bis zu 1 Minute)", "Suggesting … (up to 1 minute)") }
  };
  var dialog = null, part = null, seen = [], rows = [], busy = false, own = false, opener = null;
  function make(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function q(sel) { return dialog.querySelector(sel); }
  function build() {
    dialog = make("dialog", "ai-dialog ai-field-dialog");
    dialog.setAttribute("aria-labelledby", "ai-field-title");
    dialog.innerHTML =
      '<h2 id="ai-field-title"></h2>' +
      '<div class="ai-field-ask" data-ask>' +
        '<label class="label-title" for="ai-field-idea" data-ask-label></label>' +
        '<input type="text" id="ai-field-idea" maxlength="500" autocomplete="off" aria-describedby="ai-field-idea-hint">' +
        '<span class="hint" id="ai-field-idea-hint" data-ask-hint></span>' +
        '<div class="row-fields ai-field-more" data-more hidden>' +
          '<label>' + de_en("Anzahl", "Number") + ' <input type="number" min="1" max="15" value="3" class="narrow" data-n></label>' +
          '<label class="check"><input type="checkbox" data-reverse> ' + de_en("etwa die Hälfte umgepolt", "about half reverse-keyed") + '</label>' +
        '</div>' +
      '</div>' +
      '<p class="ai-field-status small" data-status role="status" hidden></p>' +
      '<div class="ai-field-list" data-list></div>' +
      '<p class="ai-error small" data-fail role="alert" hidden></p>' +
      '<div class="ai-field-actions">' +
        '<button type="button" class="button" data-take hidden></button>' +
        '<button type="button" class="button button-ai" data-go></button>' +
        '<button type="button" class="button button-secondary" data-cancel>' + de_en("Abbrechen", "Cancel") + '</button>' +
      '</div>' +
      '<p class="ai-field-foot small"></p>';
    var foot = dialog.querySelector(".ai-field-foot");
    Array.prototype.forEach.call(conf.children, function (c) { foot.appendChild(c.cloneNode(true)); });
    document.body.appendChild(dialog);
    q("[data-cancel]").addEventListener("click", function () { dialog.close(); });
    q("[data-go]").addEventListener("click", function () { request(); });
    q("[data-take]").addEventListener("click", take);
    q("#ai-field-idea").addEventListener("keydown", function (e) {
      if (e.key === "Enter") { e.preventDefault(); if (!busy) request(); }
    });
    // another keyword is a new question: the constructs are looked up again, earlier suggestions go
    q("#ai-field-idea").addEventListener("input", function () { own = false; });
    q("[data-list]").addEventListener("change", count);
    dialog.addEventListener("close", function () { if (opener && opener.focus) opener.focus(); });
  }
  function fail(text) {
    var p = q("[data-fail]");
    p.textContent = text || "";
    p.hidden = !text;
  }
  function setBusy(on) {
    busy = on;
    var go = q("[data-go]"), status = q("[data-status]");
    go.disabled = on; q("[data-take]").disabled = on || !chosen().length;
    go.classList.toggle("ai-busy", on);
    status.hidden = !on;
    status.textContent = on ? TEXT[part].busy : "";
  }
  function chosen() {
    return Array.prototype.filter.call(q("[data-list]").querySelectorAll("input[data-row]"), function (i) { return i.checked; })
      .map(function (i) { return rows[parseInt(i.getAttribute("data-row"), 10)]; });
  }
  function count() {
    var take = q("[data-take]"), n = chosen().length;
    if (part === "question") take.textContent = de_en("Einsetzen", "Insert");
    else take.textContent = de_en("{n} anhängen", "Append {n}").replace("{n}", n);
    take.hidden = !rows.length;
    take.disabled = busy || !n;
  }
  function open(which, by) {
    if (!dialog) build();
    part = which; seen = []; rows = []; own = false; opener = by;
    var t = TEXT[part], idea = q("#ai-field-idea"), has = parseInt(conf.getAttribute("data-statements"), 10) > 0;
    q("#ai-field-title").textContent = "✨ " + t.title;
    q("[data-ask]").hidden = part === "options";
    q("[data-ask-label]").textContent = t.ask;
    q("[data-ask-hint]").textContent = (part === "statements" && has
      ? de_en("Freiwillig: Ohne Angabe richtet sich die KI nach den vorhandenen Aussagen. ", "Optional: without it the AI follows the statements there. ") : "") +
      de_en("Bitte keine personenbezogenen Daten eingeben.", "Please do not enter personal data.");
    q("[data-more]").hidden = part !== "statements";
    var field = form && form.querySelector('textarea[name="question"]');
    idea.value = part === "question" && field ? field.value.replace(/\s+/g, " ").trim().slice(0, 500) : "";
    q("[data-list]").innerHTML = "";
    q("[data-go]").textContent = "✨ " + t.go;
    fail(""); setBusy(false); count();
    dialog.showModal();
    if (part === "options") request(); else idea.focus();
  }
  function url(kind) { return conf.getAttribute(kind).replace("PART", part); }
  function body() {
    var data = new FormData();
    data.append("csrf_token", csrfToken());
    return data;
  }
  // what is typed on the page is saved first: the suggestions follow the saved state, and the page loads anew after
  // a take-over
  function saved() { return form && form.autosaveFlush ? form.autosaveFlush() : Promise.resolve(); }
  function request() {
    if (busy) return;
    var data = body(), idea = q("#ai-field-idea").value.trim();
    if (part === "question" && !idea) { fail(de_en("Bitte kurz beschreiben, was die Frage erfassen soll.", "Please describe briefly what the question should capture.")); return; }
    data.append("idea", idea);
    data.append("n", q("[data-n]").value || "3");
    if (q("[data-reverse]").checked) data.append("reverse", "1");
    if (own) data.append("own", "1");
    seen.forEach(function (s) { data.append("seen", s); });
    fail(""); setBusy(true);
    saved().then(function () { return window.aiFetch(url("data-url"), { method: "POST", body: data }); })
      .then(function (r) {
        if ((r.headers.get("Content-Type") || "").indexOf("json") < 0) throw new Error(r.status);
        return r.json();
      })
      .then(function (d) {
        setBusy(false);
        if (d.error || d.message) { fail(d.error || d.message); return; }
        if (d.catalog) { catalog(d.catalog); return; }
        if (d.variants) show(d.variants.map(function (v) { return { text: v }; }), true);
        else show(d.options || d.statements || [], false);
      })
      .catch(function () {
        setBusy(false);
        fail(de_en("Keine Verbindung. Bitte erneut versuchen.", "No connection. Please try again."));
      });
  }
  function badge(text) { return make("span", "badge", text); }
  // replace: the three wordings of a question text take the place of the earlier ones; rows of a list are added
  function show(found, replace) {
    var list = q("[data-list]");
    if (replace || list.querySelector(".ai-field-hit")) { list.innerHTML = ""; rows = []; }
    found.forEach(function (row, n) {
      var index = rows.length;
      rows.push(row); seen.push(row.text);
      var label = make("label", "ai-field-row"), input = make("input");
      input.type = part === "question" ? "radio" : "checkbox";
      input.name = "ai-field-row";
      input.setAttribute("data-row", index);
      input.checked = part === "question" ? n === 0 : true;
      var text = make("span", "ai-field-text", row.text);
      if (row.with_text) { text.appendChild(document.createTextNode(" ")); text.appendChild(badge(de_en("mit Textfeld", "with text field"))); }
      if (row.exclusive) { text.appendChild(document.createTextNode(" ")); text.appendChild(badge(de_en("schließt andere aus", "excludes others"))); }
      if (row.reverse) { text.appendChild(document.createTextNode(" ")); text.appendChild(badge(de_en("umgepolt", "reversed"))); }
      label.appendChild(input); label.appendChild(text);
      list.appendChild(label);
    });
    q("[data-go]").textContent = "✨ " + de_en("Weitere", "More");
    count();
    var first = list.querySelector("input[data-row]:checked") || list.querySelector("input[data-row]");
    if (first) first.focus();
  }
  // the keyword names a construct: it is offered instead of home-made items; own suggestions on a second click
  function catalog(hits) {
    var list = q("[data-list]");
    list.innerHTML = ""; rows = [];
    list.appendChild(make("p", "small ai-field-hit-intro",
      de_en("Dazu gibt es ein validiertes Instrument in den Konstrukten. Ein validiertes Instrument ist eigenen Formulierungen meist vorzuziehen.",
            "There is a validated instrument for this among the constructs. A validated instrument is usually preferable to wordings of your own.")));
    hits.forEach(function (hit) {
      var box = make("div", "ai-field-hit"), head = make("div", "ai-field-hit-text");
      head.appendChild(make("strong", "", hit.name));
      var more = [hit.by, hit.items ? de_en("{n} Items", "{n} items").replace("{n}", hit.items) : "", hit.how].filter(Boolean).join(" · ");
      if (more) head.appendChild(make("span", "hint", more));
      var button = make("button", "button button-small button-secondary", de_en("Aus den Konstrukten einfügen", "Insert from the constructs"));
      button.type = "button";
      button.addEventListener("click", function () {
        button.disabled = true;
        saved().then(function () {
          var f = make("form");
          f.method = "post"; f.action = hit.url; f.hidden = true;
          var fields = { csrf_token: csrfToken() };
          Object.keys(hit.fields || {}).forEach(function (k) { fields[k] = hit.fields[k]; });
          Object.keys(fields).forEach(function (k) {
            var i = make("input"); i.type = "hidden"; i.name = k; i.value = fields[k]; f.appendChild(i);
          });
          document.body.appendChild(f);
          f.submit();
        });
      });
      box.appendChild(head); box.appendChild(button);
      list.appendChild(box);
    });
    own = true;
    q("[data-go]").textContent = "✨ " + (part === "question" ? de_en("Trotzdem formulieren", "Suggest wording anyway")
                                                                : de_en("Trotzdem vorschlagen", "Suggest anyway"));
    count();
    var first = list.querySelector("button");
    if (first) first.focus();
  }
  function take() {
    var picked = chosen();
    if (busy || !picked.length) return;
    var data = body();
    if (part === "question") data.append("text", picked[0].text);
    else data.append("rows", JSON.stringify(picked));
    fail(""); setBusy(true);
    q("[data-status]").textContent = de_en("Wird übernommen …", "Taking over …");
    saved().then(function () { return fetch(url("data-apply-url"), { method: "POST", body: data, credentials: "same-origin" }); })
      .then(function (r) {
        if ((r.headers.get("Content-Type") || "").indexOf("json") < 0) throw new Error(r.status);
        return r.json();
      })
      .then(function (d) {
        if (d.done) { window.aiGo(d.url); return; }
        setBusy(false);
        fail(d.error || de_en("Das hat nicht geklappt. Bitte erneut versuchen.", "That did not work. Please try again."));
      })
      .catch(function () {
        setBusy(false);
        fail(de_en("Keine Verbindung. Bitte erneut versuchen.", "No connection. Please try again."));
      });
  }
  document.addEventListener("click", function (e) {
    var b = e.target.closest("[data-ai-field]");
    if (!b) return;
    e.preventDefault();
    open(b.getAttribute("data-ai-field"), b);
  });
})();


// Answer options of a choice (templates/items/_choice_editor.html, UI/UX audit 2026-10-05, V16): a new option
// labelled like "keine Angabe" or "weiß nicht" is ticked as "fehlend" when its label is left; one that was there
// before keeps what was chosen.
document.addEventListener("change", function (e) {
  var label = e.target.closest && e.target.closest('input[name="option_label"]');
  var row = label && label.closest("tr.new-row");
  var box = row && row.querySelector('input[name="option_missing"]');
  if (!box || box.checked || box.dataset.suggested) return;
  if (/^\s*(keine angabe|k\.\s*a\.|weiß nicht|weiss nicht|kann ich nicht sagen|möchte ich nicht sagen|keine antwort|don'?t know|prefer not to (say|answer)|no answer)\s*\.?\s*$/i.test(label.value)) {
    box.checked = true;
    box.dataset.suggested = "1";
    box.dispatchEvent(new Event("change", { bubbles: true }));
  }
});

// Multiple choice: an option that counts as missing ("keine Angabe") excludes the others too (MultipleChoice.validate),
// so ticking "fehlend" ticks "schließt andere aus" in the same row.
document.addEventListener("change", function (e) {
  var box = e.target.matches && e.target.matches('input[name="option_missing"]') ? e.target : null;
  var row = box && box.checked && box.closest("tr");
  var alone = row && row.querySelector('input[name="option_exclusive"]');
  if (alone && !alone.checked && !alone.disabled) {
    alone.checked = true;
    alone.dispatchEvent(new Event("change", { bubbles: true }));
  }
});


// Tabs: <div data-tabs> with buttons role="tab" aria-controls="panel-id"
document.querySelectorAll("[data-tabs]").forEach(function (box) {
  var tabs = Array.prototype.slice.call(box.querySelectorAll('[role="tab"]'));
  function select(tab) {
    tabs.forEach(function (t) {
      var on = t === tab;
      t.setAttribute("aria-selected", on ? "true" : "false");
      t.tabIndex = on ? 0 : -1;
      document.getElementById(t.getAttribute("aria-controls")).hidden = !on;
    });
  }
  tabs.forEach(function (t, i) {
    t.addEventListener("click", function () { select(t); });
    t.addEventListener("keydown", function (e) {
      var d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
      if (d) { var n = tabs[(i + d + tabs.length) % tabs.length]; select(n); n.focus(); }
    });
  });
});

// "In anderer Befragung verwenden": no survey chosen beforehand (W27); as a copy the button stays locked until one
// is; linked it inserts the linked element there, or without a survey only makes the question linkable; the name
// field only for "Verknüpft" (Ralf, 2026-10-08)
document.querySelectorAll("[data-copy-target]").forEach(function (select) {
  var form = select.form, go = form.querySelector("[data-copy-go]"), name = form.querySelector("[data-use-name]");
  function sync() {
    var mode = form.querySelector("[data-use-mode]:checked");
    var link = !!mode && mode.value === "link";
    go.disabled = !select.value && !link;
    go.textContent = link ? (select.value ? go.dataset.linkWord : go.dataset.onlyWord) : go.dataset.copyWord;
    if (name) name.hidden = !link;
  }
  form.addEventListener("change", sync);
  sync();
});

// the fields drawn above are the state the page came with (autosave in app.js)
if (window.autosaveSettle) autosaveSettle();
