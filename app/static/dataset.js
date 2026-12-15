// The page "Datensatz ansehen" (surveys/dataset.html): the table of the data set, page by page from dataset_rows
// (app/surveys/dataset.py). Loaded only by that page after app.js, whose helpers it uses (de_en).
(function () {
  var box = document.querySelector("[data-dataset]");
  if (!box || !window.fetch) return;
  var pool = document.querySelector("[data-ds-pool]"), grid = box.querySelector("[data-ds-grid]");
  var state = { q: "", sort: "", desc: false, page: 1, per: 20, codes: false };
  var shownGroups = null, hiddenCols = {}, last = null, running = null, timer = null, place = -1;

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }
  function query() {
    var params = new URLSearchParams(pool ? new FormData(pool) : undefined);
    if (pool && !pool.querySelector('[name="source"]')) params.delete("source");
    params.set("q", state.q); params.set("page", state.page); params.set("n", state.per);
    if (state.sort) { params.set("sort", state.sort); if (state.desc) params.set("desc", "1"); }
    if (state.codes) params.set("codes", "1");
    return box.dataset.rowsUrl + "?" + params.toString();
  }
  // A large survey is computed in a report process (app/report_jobs.py): 202 with the job, asked again until it is
  // ready, then read; a kept table answers at once (as the counts of the tab Export, data.js).
  function load(url, signal) {
    return fetch(url, { credentials: "same-origin", headers: { "X-Report-Poll": "1" }, signal: signal }).then(function (r) {
      if (r.status === 202) {
        var next = url.split("&_report_job=")[0] + "&_report_job=" + encodeURIComponent(r.headers.get("X-Report-Job") || "");
        return new Promise(function (done) { setTimeout(done, 1000); }).then(function () { return load(next, signal); });
      }
      if (r.status === 204 && r.headers.get("X-Report-Ready") === "1") {
        return fetch(url, { credentials: "same-origin", signal: signal }).then(function (ready) {
          if (!ready.ok) throw new Error(ready.status); return ready.json();
        });
      }
      if (!r.ok) throw new Error(r.status);
      return r.json();
    });
  }
  function visible(found) {
    if (shownGroups === null) {  // at first: the blocks with the questions; the key data are many columns, one click away
      shownGroups = {};
      var blocks = found.groups.filter(function (g) { return g.key !== "meta" && g.key !== "rest"; });
      (blocks.length ? blocks : found.groups.slice(0, 1)).forEach(function (g) { shownGroups[g.key] = true; });
    }
    return found.columns.filter(function (c, i) { return i === 0 || (shownGroups[c.group] && !hiddenCols[c.name]); });
  }
  function value(v) { return v == null ? "–" : String(v); }
  function drawHead(cols) {
    var row = el("tr");
    cols.forEach(function (c) {
      var th = el("th"), button = el("button", "ds-sort");
      th.scope = "col";
      if (state.sort === c.name) th.setAttribute("aria-sort", state.desc ? "descending" : "ascending");
      button.type = "button"; button.dataset.sort = c.name; button.title = c.label || c.name;
      button.appendChild(el("span", "ds-name", c.name + (state.sort === c.name ? (state.desc ? " ▼" : " ▲") : "")));
      if (c.label) button.appendChild(el("span", "ds-label", c.label));
      th.appendChild(button);
      row.appendChild(th);
    });
    grid.tHead.replaceChildren(row);
  }
  function drawBody(found, cols) {
    var index = cols.map(function (c) { return found.columns.indexOf(c); }), rows = [];
    found.rows.forEach(function (r, k) {
      var tr = el("tr");
      tr.tabIndex = 0; tr.dataset.k = k;
      tr.setAttribute("aria-label", de_en("Zeile {n} öffnen", "Open row {n}").replace("{n}", r.n));
      index.forEach(function (i) {
        var v = r.cells[i], td = el("td", v == null ? "is-empty" : (found.columns[i].num ? "is-num" : ""), value(v));
        if (v != null && String(v).length > 40) td.title = String(v);
        tr.appendChild(td);
      });
      rows.push(tr);
    });
    if (!rows.length) {
      var td = el("td", "ds-none", state.q ? de_en("Keine Zeile passt zur Suche.", "No row matches the search.")
                                           : de_en("Keine Teilnahme im Datenpool.", "No participation in the data pool."));
      td.colSpan = cols.length; rows.push(el("tr")); rows[0].appendChild(td);
    }
    grid.tBodies[0].replaceChildren.apply(grid.tBodies[0], rows);
  }
  function drawGroups(found) {
    var holder = box.querySelector("[data-ds-groups]"), chips = found.groups.map(function (g) {
      var b = el("button", "chip" + (shownGroups[g.key] ? " on" : ""), g.name);
      b.type = "button"; b.dataset.group = g.key; b.setAttribute("aria-pressed", shownGroups[g.key] ? "true" : "false");
      return b;
    });
    holder.replaceChildren.apply(holder, chips);
  }
  function drawCols(found) {
    var holder = document.querySelector("[data-ds-cols]"), parts = [];
    found.groups.forEach(function (g) {
      var set = el("fieldset", "ds-col-group"), legend = el("legend", null, g.name);
      set.appendChild(legend);
      found.columns.forEach(function (c, i) {
        if (i === 0 || c.group !== g.key) return;
        var label = el("label", "check"), box_ = el("input");
        box_.type = "checkbox"; box_.value = c.name; box_.checked = !!shownGroups[g.key] && !hiddenCols[c.name];
        label.appendChild(box_); label.appendChild(document.createTextNode(" " + c.name));
        set.appendChild(label);
      });
      if (set.children.length > 1) parts.push(set);
    });
    holder.replaceChildren.apply(holder, parts);
  }
  function drawPager(found) {
    var range = box.querySelector("[data-ds-range]"), links = box.querySelector("[data-ds-pages]"), out = [];
    var first = (found.page - 1) * found.per + 1, lastRow = Math.min(found.page * found.per, found.matched);
    range.textContent = found.matched
      ? de_en("{a}–{b} von {n}", "{a}–{b} of {n}").replace("{a}", first).replace("{b}", lastRow).replace("{n}", found.matched)
      : "";
    function link(n, text, current) {
      var b = el("button", "pager-link" + (current ? " is-current" : ""), text);
      b.type = "button";
      if (n == null) { b.disabled = true; b.classList.add("is-off"); } else b.dataset.page = n;
      if (current) b.setAttribute("aria-current", "page");
      out.push(b);
    }
    link(found.page > 1 ? found.page - 1 : null, de_en("Zurück", "Previous"));
    var gap = false;
    for (var n = 1; n <= found.pages; n++) {
      if (n === 1 || n === found.pages || Math.abs(n - found.page) <= 1) { link(n, String(n), n === found.page); gap = false; }
      else if (!gap) { out.push(el("span", "pager-gap", "…")); gap = true; }
    }
    link(found.page < found.pages ? found.page + 1 : null, de_en("Weiter", "Next"));
    links.replaceChildren.apply(links, out);
  }
  function drawCount(found) {
    var line = document.querySelector("[data-ds-count]"), cols = visible(found).length;
    line.replaceChildren(
      el("span", null, de_en("{n} Zeilen im Datenpool", "{n} rows in the data pool").replace("{n}", found.total)),
      el("span", null, de_en("{a} von {b} Spalten gezeigt", "{a} of {b} columns shown").replace("{a}", cols).replace("{b}", found.columns.length)),
      el("span", "muted", state.q ? de_en("{n} Treffer", "{n} matches").replace("{n}", found.matched) : ""));
  }
  function draw() {
    var cols = visible(last);
    drawHead(cols); drawBody(last, cols); drawGroups(last); drawPager(last); drawCount(last);
  }
  function update(then) {
    if (running) running.abort();
    running = window.AbortController ? new AbortController() : null;
    box.setAttribute("aria-busy", "true");
    load(query(), running ? running.signal : undefined).then(function (found) {
      last = found; state.page = found.page;
      var now = new Date();
      document.querySelector("[data-ds-stand]").textContent = de_en("Stand {t} Uhr", "As of {t}")
        .replace("{t}", String(now.getHours()).padStart(2, "0") + ":" + String(now.getMinutes()).padStart(2, "0"));
      draw();
      box.removeAttribute("aria-busy");
      if (then) then();
    }).catch(function (err) {
      if (err && err.name === "AbortError") return;
      box.removeAttribute("aria-busy");
      document.querySelector("[data-ds-count]").textContent = de_en(
        "Der Datensatz ließ sich nicht laden. Bitte die Seite neu laden, ggf. neu anmelden.",
        "The data set could not be loaded. Please reload the page, sign in again if needed.");
    });
  }
  function openRow(k) {
    var r = last && last.rows[k];
    if (!r) return;
    place = k;
    var dialog = document.getElementById("dlg-ds-row"), body = dialog.querySelector("[data-ds-record]"), rows = [], group = null;
    document.getElementById("dlg-ds-row-title").textContent = last.columns[0].name + " " + value(r.cells[0]);
    dialog.querySelector("[data-ds-row-place]").textContent =
      de_en("Zeile {n} von {m}", "Row {n} of {m}").replace("{n}", r.n).replace("{m}", last.total);
    last.columns.forEach(function (c, i) {
      if (c.group !== group) {
        group = c.group;
        var head = el("tr", "ds-record-group"), td = el("td", null, (last.groups.filter(function (g) { return g.key === group; })[0] || {}).name);
        td.colSpan = 2; head.appendChild(td); rows.push(head);
      }
      var tr = el("tr"), name = el("th", null, c.name);
      name.scope = "row";
      if (c.label) name.appendChild(el("span", "ds-label", c.label));
      tr.appendChild(name);
      tr.appendChild(el("td", r.cells[i] == null ? "is-empty" : "", r.cells[i] == null ? de_en("keine Angabe", "no value") : String(r.cells[i])));
      rows.push(tr);
    });
    body.replaceChildren.apply(body, rows);
    dialog.querySelector("[data-ds-prev]").disabled = last.page === 1 && k === 0;
    dialog.querySelector("[data-ds-next]").disabled = last.page === last.pages && k === last.rows.length - 1;
    if (!dialog.open && dialog.showModal) dialog.showModal();
  }
  function step(by) {  // the row before or after, also on the page before or after
    var k = place + by;
    if (k >= 0 && k < last.rows.length) return openRow(k);
    state.page += by;
    update(function () { openRow(by > 0 ? 0 : last.rows.length - 1); });
  }

  if (pool) pool.addEventListener("change", function () { pool.submit(); });  // the address keeps the data pool
  box.querySelector("[data-ds-search]").addEventListener("input", function (e) {
    clearTimeout(timer);
    timer = setTimeout(function () { state.q = e.target.value.trim(); state.page = 1; update(); }, 300);
  });
  box.querySelectorAll("[data-ds-shown]").forEach(function (r) {
    r.addEventListener("change", function () { state.codes = r.value === "codes" && r.checked; update(); });
  });
  box.querySelector("[data-ds-per]").addEventListener("change", function (e) { state.per = +e.target.value; state.page = 1; update(); });
  box.querySelector("[data-ds-pages]").addEventListener("click", function (e) {
    var b = e.target.closest("[data-page]");
    if (b) { state.page = +b.dataset.page; update(); }
  });
  box.querySelector("[data-ds-groups]").addEventListener("click", function (e) {
    var b = e.target.closest("[data-group]");
    if (!b || !last) return;
    shownGroups[b.dataset.group] = !shownGroups[b.dataset.group];
    draw();
  });
  grid.tHead.addEventListener("click", function (e) {
    var b = e.target.closest("[data-sort]");
    if (!b) return;
    if (state.sort === b.dataset.sort) state.desc = !state.desc; else { state.sort = b.dataset.sort; state.desc = false; }
    state.page = 1; update();
  });
  grid.tBodies[0].addEventListener("click", function (e) {
    var tr = e.target.closest("tr[data-k]");
    if (tr) openRow(+tr.dataset.k);
  });
  grid.tBodies[0].addEventListener("keydown", function (e) {
    var tr = e.target.closest("tr[data-k]");
    if (tr && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); openRow(+tr.dataset.k); }
  });
  document.querySelector("[data-ds-prev]").addEventListener("click", function () { step(-1); });
  document.querySelector("[data-ds-next]").addEventListener("click", function () { step(1); });
  document.querySelector('[data-dialog-open="dlg-ds-cols"]').addEventListener("click", function () { if (last) drawCols(last); });
  document.querySelector("[data-ds-cols]").addEventListener("change", function (e) {
    var c = last.columns.filter(function (x) { return x.name === e.target.value; })[0];
    if (!c) return;
    if (e.target.checked) { delete hiddenCols[c.name]; shownGroups[c.group] = true; } else hiddenCols[c.name] = true;
    draw();
  });
  function every(on) {
    last.groups.forEach(function (g) { shownGroups[g.key] = on; });
    hiddenCols = {};
    drawCols(last); draw();
  }
  document.querySelector("[data-ds-cols-all]").addEventListener("click", function () { every(true); });
  document.querySelector("[data-ds-cols-none]").addEventListener("click", function () { every(false); });
  document.querySelector("[data-ds-reload]").addEventListener("click", function () { update(); });
  update();
})();
