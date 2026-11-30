// Feld page: who is in the survey right now. One dot per participant (at most 250, a fixed selection: field_live) on a horizontal line (position in the questionnaire,
// 0 % to 100 %), jittered vertically; deep blue right after a page, fading out after 10 minutes. Drawn at the real
// width (no stretching), again when the window is resized.
(function () {
  var box = document.querySelector("[data-live-strip]");
  if (!box) return;
  var svg = box.querySelector("svg"), NS = "http://www.w3.org/2000/svg", last = null;
  var said = box.querySelector("[data-live-summary]");
  // the dots in words (WCAG 1.1.1): how many, by third of the questionnaire and by how recently they sent a page;
  // only counts, nobody to pick out. Written only when it changed, so the live region does not repeat itself every 30 s.
  function summary(data) {
    if (!said) return;
    var thirds = [0, 0, 0], recent = 0, older = 0;
    data.people.forEach(function (p) {
      if (p.a >= data.window) return;
      thirds[Math.min(2, Math.floor(Math.max(0, p.p) * 3))] += 1;
      if (p.a < 180) recent += 1; else older += 1;
    });
    var n = recent + older, all = Math.max(n, data.n || 0), text;
    if (!n) text = de_en("Gerade ist niemand in der Befragung.", "Nobody is in the survey right now.");
    else {
      text = (all === 1 ? de_en("1 Person ist gerade in der Befragung.", "1 person is in the survey right now.")
        : de_en("{n} Personen sind gerade in der Befragung.", "{n} people are in the survey right now.").replace("{n}", all))
        // more than the server shows (field_live, LIVE_SHOWN): the counts below are of the fixed selection drawn
        + (all > data.people.length ? " " + de_en("Gezeigt ist eine feste Auswahl von {k}; die folgenden Zahlen gelten für sie.",
                                                  "Shown is a fixed selection of {k}; the following numbers refer to it.").replace("{k}", data.people.length) : "")
        + " " + de_en("Im ersten Drittel des Fragebogens: {a}, im zweiten: {b}, im letzten: {c}.",
                      "In the first third of the questionnaire: {a}, in the second: {b}, in the last: {c}.")
          .replace("{a}", thirds[0]).replace("{b}", thirds[1]).replace("{c}", thirds[2])
        + " " + de_en("Letzte Seite vor weniger als 3 Minuten: {r}, vor 3 bis 10 Minuten: {o}.",
                      "Last page less than 3 minutes ago: {r}, 3 to 10 minutes ago: {o}.").replace("{r}", recent).replace("{o}", older);
    }
    if (said.textContent !== text) said.textContent = text;
  }
  function el(name, attrs) { var e = document.createElementNS(NS, name); for (var k in attrs) e.setAttribute(k, attrs[k]); svg.appendChild(e); return e; }
  function draw(data) {
    last = data;
    summary(data);
    if (data.outside) {  // who is in an external section right now (app/external.py)
      var now = document.querySelector("[data-outside-now]"), gone = document.querySelector("[data-outside-gone]");
      if (now) now.textContent = data.outside.now;
      if (gone) gone.textContent = data.outside.gone;
    }
    var W = Math.max(280, svg.clientWidth || box.clientWidth), Hh = 124, L = 12, R = W - 14, TOP = 12, BOT = 76;
    svg.setAttribute("viewBox", "0 0 " + W + " " + Hh);
    svg.innerHTML = "";
    el("line", { x1: L, x2: R, y1: BOT + 6, y2: BOT + 6, class: "live-axis" });
    var step = (R - L) >= 420 ? 20 : 25;  // 0 % to 100 % in steps of 20 (or 25 on narrow screens)
    for (var pct = 0; pct <= 100; pct += step) {
      var x = L + (R - L) * pct / 100;
      el("line", { x1: x, x2: x, y1: BOT + 3, y2: BOT + 10, class: "live-tick" });
      el("text", { x: x, y: BOT + 26, class: "live-label" + (pct === 0 ? " live-label-start" : pct === 100 ? " live-label-end" : "") }).textContent = pct + de_en(" %", "%");
    }
    el("text", { x: (L + R) / 2, y: BOT + 44, class: "live-label live-axis-title" }).textContent = de_en("Position im Fragebogen", "Position in the questionnaire");
    // smaller dots from 100 on, so the up to 250 the server sends (field_live) do not merge into one patch: 5 px at
    // 100, 3.5 px at 250
    var shown = data.people.length, radius = shown <= 100 ? 5 : Math.max(3.5, 5 - 1.5 * (shown - 100) / 150);
    data.people.forEach(function (p) {
      var fresh = Math.max(0, 1 - p.a / data.window);  // 1 = just now, 0 = ten minutes without a new page
      if (fresh <= 0) return;
      el("circle", { cx: L + (R - L) * p.p, cy: TOP + (BOT - TOP) * p.j, r: radius, class: "live-person",
                     style: "fill-opacity:" + (0.08 + 0.92 * fresh).toFixed(2) });
    });
  }
  var seen = null;  // the time of the last state that arrived; a failure keeps the picture and says how old it is
  function load() {
    fetch(box.dataset.url, { headers: { Accept: "application/json" } })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (d) { seen = saveClock(); stale(box); draw(d); })
      .catch(function () {
        stale(box, seen ? de_en("Aktualisierung unterbrochen, das Bild zeigt den Stand von " + seen + ".", "Update interrupted; the picture shows the state of " + seen + ".")
                        : de_en("Wer gerade in der Befragung ist, konnte nicht geladen werden.", "Who is in the survey right now could not be loaded."), load);
      });
  }
  load();
  setInterval(function () { if (!document.hidden) load(); }, 30000);
  var t = null;
  window.addEventListener("resize", function () { clearTimeout(t); t = setTimeout(function () { if (last) draw(last); }, 150); });
})();
