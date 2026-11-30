// Quality assurance page: a movable speeder threshold (Leiner 2019) over the completion times as a histogram
// with the median (a box without <svg> shows the numbers only). The slider belongs to the form that saves
// the threshold; data-form names the data pool form whose sources decide which times are shown.
document.querySelectorAll("[data-speed]").forEach(function (box) {
  var data = JSON.parse(box.dataset.speed);
  var range = box.querySelector("[data-speed-range]"), svg = box.querySelector("svg");
  var realBox = box.querySelector("[data-speed-real]"), base = box.querySelector("[data-speed-base]");
  var NS = "http://www.w3.org/2000/svg", W = 600, H = 166, PAD = 26, TOP = 20;  // TOP: room for the label of the median
  var times, median, top, bw, nb = 30, bars, fast, binned, ymax, cut, shade;
  // every duration of the box as "1:36 Min.", as the median (UI/UX audit 2026-10-09, X62: not "1,6 Min." beside "3:13 Min.")
  function fmt(s) {
    var r = Math.round(s);
    return r >= 60 ? Math.floor(r / 60) + ":" + String(r % 60).padStart(2, "0") + de_en(" Min.", " min") : r + " s";
  }
  function el(name, attrs, text) {
    var e = document.createElementNS(NS, name);
    for (var k in attrs) e.setAttribute(k, attrs[k]);
    if (text) e.textContent = text;
    svg.appendChild(e); return e;
  }
  function x(t) { return PAD + (W - 2 * PAD) * Math.min(t, top) / top; }
  function draw() {
    var set = realBox.checked ? data.real : data.all;
    base.value = realBox.checked ? "real" : "all";
    times = set.times; median = set.median;
    var empty = !times.length;
    box.querySelector("[data-speed-empty]").hidden = !empty;
    box.querySelector("[data-speed-body]").hidden = empty;
    if (empty) return;
    // a duration as on the dashboards and the timeline: "3:09 Min." (UI/UX audit 2026-10-05, V73)
    box.querySelector("[data-speed-median]").textContent = fmt(median);
    if (!svg) return update();
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    top = Math.max(median * 3, times[Math.floor(times.length * 0.95)] || 0, 60);  // long tail in the last bin
    bw = top / nb;
    var bins = new Array(nb).fill(0);
    binned = bins.map(function () { return []; });
    times.forEach(function (t) { var i = Math.min(nb - 1, Math.floor(t / bw)); bins[i] += 1; binned[i].push(t); });
    ymax = Math.max.apply(null, bins) || 1;
    svg.setAttribute("viewBox", "0 0 " + W + " " + H);
    shade = el("rect", { x: PAD, y: TOP, height: H - PAD - TOP, class: "speed-zone" });
    bars = bins.map(function (n, i) {
      var h = (H - PAD - TOP - 4) * n / ymax;
      return el("rect", { x: x(i * bw) + 1, y: H - PAD - h, width: Math.max(1, x(bw) - PAD - 2), height: h, class: "speed-bar" });
    });
    // the speeders of a bin in red, as high as their number: a bar the limit cuts is red in part, not neutral
    fast = bins.map(function (n, i) {
      return el("rect", { x: x(i * bw) + 1, y: H - PAD, width: Math.max(1, x(bw) - PAD - 2), height: 0, class: "speed-bar is-speeder" });
    });
    el("line", { x1: x(median), x2: x(median), y1: TOP, y2: H - PAD, class: "speed-median" });
    // above the plot, so it never sits on a bar
    el("text", { x: x(median), y: TOP - 6, class: "speed-label", "text-anchor": "middle" }, "Median");
    cut = el("line", { y1: TOP, y2: H - PAD, class: "speed-cut" });
    el("line", { x1: PAD, x2: W - PAD, y1: H - PAD, y2: H - PAD, class: "speed-axis" });
    // counts: grid lines at the highest bar and its half, labelled on the left (UI/UX audit 2026-10-05, V77)
    [ymax, Math.round(ymax / 2)].forEach(function (v) {
      if (!v) return;
      var y = H - PAD - (H - PAD - TOP - 4) * v / ymax;
      el("line", { x1: PAD, x2: W - PAD, y1: y, y2: y, class: "speed-grid" });
      el("text", { x: PAD - 4, y: y + 4, class: "speed-tick", "text-anchor": "end" }, String(v));
    });
    // a stroke every minute (every 2, 5 or 10 on long surveys), labelled where there is room
    var step = [1, 2, 5, 10, 15, 30].find(function (m) { return top / 60 / m <= 8; }) || 60;
    for (var m = step; m * 60 < top; m += step) {
      el("line", { x1: x(m * 60), x2: x(m * 60), y1: H - PAD, y2: H - PAD + 4, class: "speed-axis" });
      if (x(top) - x(m * 60) > 50) el("text", { x: x(m * 60), y: H - 6, class: "speed-tick", "text-anchor": "middle" }, m + de_en(" Min.", " min"));
    }
    el("text", { x: x(0), y: H - 6, class: "speed-tick", "text-anchor": "start" }, "0");
    el("text", { x: x(top), y: H - 6, class: "speed-tick", "text-anchor": "end" }, "≥ " + fmt(top));
    // the same as a table and a sentence for screen readers
    var table = box.querySelector("[data-speed-table]");
    if (table) {
      table.innerHTML = bins.map(function (n, i) {
        var a = i * bw, b = (i + 1) * bw;
        return n ? "<tr><td>" + (i === nb - 1 ? de_en("ab ", "from ") + fmt(a) : fmt(a) + de_en(" bis unter ", " to under ") + fmt(b)) + "</td><td>" + n + "</td></tr>" : "";
      }).join("");
    }
    update();
  }
  function update() {
    if (!times.length) return;
    var pct = parseInt(range.value, 10), limit = median * pct / 100;
    var n = times.filter(function (t) { return t < limit; }).length;
    box.querySelector("[data-speed-pct]").textContent = pct;
    box.querySelector("[data-speed-cut]").textContent = de_en("unter ", "under ") + fmt(limit);
    box.querySelector("[data-speed-n]").textContent = n + de_en(" von ", " of ") + times.length + " (" + Math.round(n / times.length * 100) + de_en(" %)", "%)");
    if (!svg) return;
    svg.setAttribute("aria-label", de_en("Bearbeitungszeiten von " + times.length + " Teilnahmen, Median " + fmt(median) +
      ", Schwelle " + fmt(limit) + ": " + n + " darunter", "Completion times of " + times.length + " participations, median " + fmt(median) +
      ", threshold " + fmt(limit) + ": " + n + " below"));
    cut.setAttribute("x1", x(limit)); cut.setAttribute("x2", x(limit));
    shade.setAttribute("width", Math.max(0, x(limit) - PAD));
    fast.forEach(function (b, i) {
      var h = (H - PAD - TOP - 4) * binned[i].filter(function (t) { return t < limit; }).length / ymax;
      b.setAttribute("y", H - PAD - h); b.setAttribute("height", h);
    });
  }
  range.addEventListener("input", update);
  realBox.addEventListener("change", draw);
  // the data pool (checkboxes "source" of the same form) changes the times at once
  var form = box.dataset.form && document.getElementById(box.dataset.form);
  if (form && data.by_source) {
    form.addEventListener("change", function (e) {
      if (e.target.name !== "source") return;
      var chosen = Array.prototype.map.call(form.querySelectorAll('input[name="source"]:checked'), function (c) { return c.value; });
      var t = [];
      chosen.forEach(function (src) { t = t.concat(data.by_source[src] || []); });
      t.sort(function (a, b) { return a - b; });
      var m = t.length ? (t.length % 2 ? t[(t.length - 1) / 2] : (t[t.length / 2 - 1] + t[t.length / 2]) / 2) : null;
      data.real = data.all = { times: t, median: m };
      draw();
    });
  }
  draw();
});

// The speeder rule (radios "speeder_rule"): only the part of the chosen rule is shown.
document.querySelectorAll("[data-speed-rule]").forEach(function (group) {
  var section = group.closest("section");
  group.addEventListener("change", function (e) {
    if (e.target.name !== "speeder_rule") return;
    section.querySelectorAll("[data-rule-box]").forEach(function (b) { b.hidden = b.dataset.ruleBox !== e.target.value; });
  });
});

// Relative speed index (Leiner 2019) of every completed participation as a histogram from 0 to 3, with the
// typical speed (1) and the limit: who lies above it is a speeder (red; a bar the limit cuts is red in part).
document.querySelectorAll("[data-rsi]").forEach(function (box) {
  var values = JSON.parse(box.dataset.rsi).values, range = box.querySelector("[data-rsi-range]"), svg = box.querySelector("svg");
  var NS = "http://www.w3.org/2000/svg", W = 600, H = 166, PAD = 22, TOP = 20, TOPV = 3, nb = 30, bw = TOPV / nb;
  var fast = [], binned = [], ymax = 1, cut, shade;
  function de(v) { return uiNum(v, 1); }
  function el(name, attrs, text) {
    var e = document.createElementNS(NS, name);
    for (var k in attrs) e.setAttribute(k, attrs[k]);
    if (text) e.textContent = text;
    svg.appendChild(e); return e;
  }
  function x(v) { return PAD + (W - 2 * PAD) * Math.min(v, TOPV) / TOPV; }
  if (svg && values.length) {
    var bins = new Array(nb).fill(0);
    binned = bins.map(function () { return []; });
    // whole hundredths: 2.00 sits in the bin from 2.0 (floating point would put it below)
    values.forEach(function (v) { var i = Math.min(nb - 1, Math.floor(Math.round(v * 100) / 10)); bins[i] += 1; binned[i].push(v); });
    ymax = Math.max.apply(null, bins) || 1;
    svg.setAttribute("viewBox", "0 0 " + W + " " + H);
    shade = el("rect", { y: TOP, height: H - PAD - TOP, class: "speed-zone" });
    bins.forEach(function (n, i) {
      var h = (H - PAD - TOP - 4) * n / ymax;
      el("rect", { x: x(i * bw) + 1, y: H - PAD - h, width: Math.max(1, x(bw) - PAD - 2), height: h, class: "speed-bar" });
    });
    fast = bins.map(function (n, i) {
      return el("rect", { x: x(i * bw) + 1, y: H - PAD, width: Math.max(1, x(bw) - PAD - 2), height: 0, class: "speed-bar is-speeder" });
    });
    el("line", { x1: x(1), x2: x(1), y1: TOP, y2: H - PAD, class: "speed-median" });
    el("text", { x: x(1), y: TOP - 6, class: "speed-label", "text-anchor": "middle" }, de_en("typisch (1)", "typical (1)"));
    cut = el("line", { y1: TOP, y2: H - PAD, class: "speed-cut" });
    el("line", { x1: PAD, x2: W - PAD, y1: H - PAD, y2: H - PAD, class: "speed-axis" });
    [0, 1, 2, 3].forEach(function (v, i) {
      el("text", { x: x(v), y: H - 6, class: "speed-tick", "text-anchor": i === 0 ? "start" : i === 3 ? "end" : "middle" }, de(v));
    });
  }
  function update() {
    var limit = parseFloat(range.value);
    box.querySelector("[data-rsi-limit]").textContent = de(limit);
    var count = box.querySelector("[data-rsi-n]");
    if (!values.length || !count) return;
    var n = values.filter(function (v) { return v > limit; }).length;
    count.textContent = n + de_en(" von ", " of ") + values.length + " (" + Math.round(n / values.length * 100) + de_en(" %)", "%)");
    if (!svg) return;
    cut.setAttribute("x1", x(limit)); cut.setAttribute("x2", x(limit));
    shade.setAttribute("x", x(limit)); shade.setAttribute("width", Math.max(0, W - PAD - x(limit)));
    fast.forEach(function (b, i) {
      var h = (H - PAD - TOP - 4) * binned[i].filter(function (v) { return v > limit; }).length / ymax;
      b.setAttribute("y", H - PAD - h); b.setAttribute("height", h);
    });
  }
  range.addEventListener("input", update);
  update();
});
