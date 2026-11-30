// The results pages (surveys/results.html, the interview results and the analysis pages): links into folds and the
// Van Westendorp charts (architecture review 2026-11-29, E9). Loaded only by those pages after app.js, whose helpers it uses (de_en, flash,
// csrfToken ...). The code is moved unchanged from app.js.

// Results page: a link to a place inside folds ("Unterschiede auf einen Blick" to the folded comparison of a question,
// UI/UX audit 2026-10-07, S6; an address with #lc-12 or #holdout-12 in the folded parts of a choice model, S7) opens
// every fold around it first, then goes there.
(function () {
  var page = document.querySelector(".results-page");
  if (!page) return;
  function reveal(id) {
    var target = id && document.getElementById(id);
    if (!target || !page.contains(target)) return false;
    for (var d = target; d; d = d.parentElement && d.parentElement.closest("details")) {
      if (d.tagName === "DETAILS") d.open = true;
    }
    if (target.tagName === "DETAILS") target.open = true;
    foldAllShow();
    target.scrollIntoView({ block: "start" });
    return true;
  }
  page.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest('a[href^="#"]');
    if (!a) return;
    var id = safeDecode(a.getAttribute("href").slice(1));
    var target = id && document.getElementById(id);
    if (!target || !target.closest("details:not([open])") && !(target.tagName === "DETAILS" && !target.open)) return;
    e.preventDefault();
    try { history.pushState(history.state, "", "#" + id); } catch (err) { /* only the address */ }
    reveal(id);
  });
  // an address of the results page kept from before the analyses had pages of their own (#hb-12, #lc-12, #sim-12,
  // #quality-12, #holdout-12, #lc-profile-12, #ww-12): on to the page of that analysis, with what the address named
  function moved(id) {
    // the same for the structural equation model (#sem, #sem-step1, #sem-versions …), the models over the waves
    // (#panel, #panel-cross …) and the vignettes (#vignetten-vig1)
    var m = /^(?:hb|hb-part|hb-quality|lc|lc-part|lc-fold|lc-profile|sim|quality|holdout|ww)-(\d+)$/.exec(id || "");
    var model = /^(sem|panel|vignetten)(?:-.+)?$/.exec(id || "");
    if ((!m && !model) || document.getElementById(id)) return false;
    var key = m ? m[1] : { sem: "sem", panel: "panel", vignetten: "vignettes" }[model[1]];
    var link = page.querySelector('[data-analysis-link="' + key + '"]');
    if (!link) return false;
    var p = new URLSearchParams(location.search);
    p.delete("go");
    var query = p.toString();
    location.replace(link.pathname + (query ? "?" + query : "") + "#" + id);
    return true;
  }
  if (location.hash && !moved(safeDecode(location.hash.slice(1)))) reveal(safeDecode(location.hash.slice(1)));
  window.addEventListener("hashchange", function () {
    var id = safeDecode(location.hash.slice(1));
    if (!moved(id)) reveal(id);
  });
})();

// Van Westendorp charts (results page): crosshair and tooltip with every curve at the nearest price
(function () {
  document.querySelectorAll("[data-psm-chart]").forEach(function (fig) {
    var d = JSON.parse(fig.querySelector("[data-psm-data]").textContent);
    var svg = fig.querySelector("svg"), hit = fig.querySelector("[data-psm-hit]");
    var cross = fig.querySelector("[data-psm-cross]"), tip = fig.querySelector("[data-psm-tip]");
    if (!d.rows.length) return;
    // half up (kaufmännisch) from the decimal text, as the server rounds (1.005 -> 1,01); always `places` places, so
    // prices of the same chart read alike (2,50 next to 2,75, not 2,5); 2.50 on an English page (Z-2)
    function num(v, places) { return uiNum(v, places); }
    // unit and curve names are researcher text: escaped, never markup
    function show(evt) {
      var pt = svg.createSVGPoint(); pt.x = evt.clientX; pt.y = evt.clientY;
      var loc = pt.matrixTransform(svg.getScreenCTM().inverse());
      var price = d.lo + (loc.x - d.x0) / (d.x1 - d.x0) * (d.hi - d.lo);
      var row = d.rows.reduce(function (best, r) { return Math.abs(r[0] - price) < Math.abs(best[0] - price) ? r : best; }, d.rows[0]);
      var x = d.x0 + (row[0] - d.lo) / ((d.hi - d.lo) || 1) * (d.x1 - d.x0);
      cross.setAttribute("x1", x); cross.setAttribute("x2", x); cross.removeAttribute("hidden");
      tip.innerHTML = "<b>" + num(row[0], 2) + (d.unit ? " " + esc(d.unit) : "") + "</b>" + d.keys.map(function (k, i) {
        var v = row[i + 1];
        return "<br>" + esc(d.names[k]) + ": <b>" + (d.fmt === "pct" ? uiPercent(v) : num(v, 2)) + "</b>";
      }).join("");
      tip.hidden = false;
      var box = fig.getBoundingClientRect(), px = x / svg.viewBox.baseVal.width * box.width;
      tip.style.left = Math.min(Math.max(px + 12, 0), box.width - tip.offsetWidth) + "px";
    }
    hit.addEventListener("mousemove", show);
    hit.addEventListener("mouseleave", function () { tip.hidden = true; cross.setAttribute("hidden", ""); });
  });
})();
