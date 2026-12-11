// The page "Datenerhebung" (surveys/field.html): the participation link with its language, the values of a parameter,
// the link label, the length of the field time and the templates of participant pools (architecture review 2026-11-29, E9). Loaded only by that page after app.js, whose helpers it uses (de_en, flash,
// csrfToken ...). The code is moved unchanged from app.js.

// the allowed values of a parameter with many values or links per person show as a count; "bearbeiten" shows the list
document.addEventListener("click", function (e) {
  var b = e.target.closest && e.target.closest("[data-allowed-edit]");
  if (!b) return;
  var sum = b.closest("[data-allowed-sum]"), input = sum.parentNode.querySelector('input[name="param_allowed"]');
  sum.hidden = true; input.hidden = false; input.focus();
});

// "Datenerhebung" → "Teilnahmelink": the language picked next to the link goes into the link to copy, "Öffnen" and the
// QR code as ?lang= (was a table with a link per language)
document.querySelectorAll("[data-link-lang]").forEach(function (select) {
  var row = select.closest(".copy-row"), input = row.querySelector("[data-base]");
  var open = row.querySelector("[data-link-open]"), qr = row.querySelector("[data-link-qr]");
  var qrBase = qr && qr.getAttribute("href");
  select.addEventListener("change", function () {
    var base = input.getAttribute("data-base"), code = select.value;
    var url = code ? base + (base.indexOf("?") < 0 ? "?" : "&") + "lang=" + encodeURIComponent(code) : base;
    input.value = url;
    if (open) open.href = url;
    if (qr) qr.href = code ? qrBase + (qrBase.indexOf("?") < 0 ? "?" : "&") + "name=lang&value=" + encodeURIComponent(code) : qrBase;
  });
});

// Link label: live availability check; setting one asks for confirmation, then registers after 3 seconds
(function () {
  document.querySelectorAll("[data-label-form]").forEach(function (box) {
    var form = box.tagName === "FORM" ? box : box.closest("form");
    var input = box.querySelector("[data-label-input]");
    var state = box.querySelector("[data-label-state]");
    if (!form || !input) return;
    var timer = null, confirmed = false;
    function show(text, cls) { state.textContent = text; state.className = "small label-state " + (cls || "muted"); }
    input.addEventListener("input", function () {
      clearTimeout(timer);
      var value = input.value.trim().toLowerCase();
      if (!value) { show(""); return; }
      timer = setTimeout(function () {
        fetch(box.dataset.labelCheck + "?label=" + encodeURIComponent(value), { headers: { Accept: "application/json" } })
          .then(function (r) { return r.json(); })
          .then(function (d) {
            if (input.value.trim().toLowerCase() !== d.label) return;
            if (d.error) show(d.error, "bad"); else show(de_en("„" + d.label + "“ ist frei.", "“" + d.label + "” is free."), "ok");
          })
          .catch(function () {});
      }, 300);
    });
    form.addEventListener("submit", function (ev) {
      var value = input.value.trim().toLowerCase();
      if (confirmed || !value) return;
      ev.preventDefault();
      var submitter = ev.submitter;
      askConfirm({ title: de_en("Kurzname „" + value + "“ festlegen?", "Set the short name “" + value + "”?"), ok: de_en("Kurzname festlegen", "Set short name"),
                   note: de_en("Ein einmal genutzter Kurzname bleibt dauerhaft vergeben und lässt sich nicht zurücknehmen " +
                               "oder an eine andere Befragung weitergeben.",
                               "A short name once used stays taken for good and cannot be withdrawn or passed on to another survey.") }).then(function (yes) {
        if (!yes) return;
        var hidden = form.querySelector('input[name="confirm"]');
        if (!hidden) { hidden = document.createElement("input"); hidden.type = "hidden"; hidden.name = "confirm"; form.appendChild(hidden); }
        hidden.value = "1";
        var buttons = form.querySelectorAll("button");
        buttons.forEach(function (b) { b.disabled = true; });
        var left = 3;
        function tick() {
          if (left === 0) {
            confirmed = true;
            buttons.forEach(function (b) { b.disabled = false; });
            if (form.requestSubmit) form.requestSubmit(submitter || undefined); else form.submit();
            return;
          }
          show(de_en("Kurzname „" + value + "“ wird registriert … ", "Short name “" + value + "” is being registered … ") + left, "muted");
          left -= 1;
          setTimeout(tick, 1000);
        }
        tick();
      });
    });
  });
})();

// Field end: length of the field time in days, today and the end day included, shown next to the date ("(30 Tage)")
document.querySelectorAll("[data-days-from]").forEach(function (input) {
  var out = input.parentNode.querySelector("[data-days-out]");
  function update() {
    var from = new Date(input.dataset.daysFrom + "T00:00:00"), to = new Date(input.value + "T00:00:00");
    if (!out) return;
    if (!input.value || isNaN(to)) { out.textContent = ""; return; }
    var days = Math.round((to - from) / 86400000) + 1;  // today and the end day both count: today to today is 1 day
    out.textContent = "(" + (days === 1 ? de_en("1 Tag", "1 day") : de_en(days + " Tage", days + " days")) + ")";
  }
  input.addEventListener("input", update);
  input.addEventListener("change", update);
  update();
});

// Scans being read (surveys/_paper.html): the lines and bars follow every few seconds, as the transcription of an
// interview does; once nothing is read any more, a link loads the page with the new sheets (UX review 2026-12, E12).
(function () {
  var box = document.querySelector("[data-paper-progress]");
  if (!box || !window.fetch) return;
  var list = box.querySelector("[data-paper-lines]"), finished = box.querySelector("[data-paper-finished]");
  var shown = "";
  function draw(lines) {
    var now = JSON.stringify(lines);
    if (now === shown) return;  // the same words are not announced again (role=status)
    shown = now;
    list.textContent = "";
    lines.forEach(function (u) {
      var li = document.createElement("li"), text = document.createElement("span");
      text.textContent = u.file + ": " + u.text;
      li.appendChild(text);
      if (u.total && !u.stale) {
        var bar = document.createElement("progress");
        bar.max = Math.max(1, u.total);
        bar.value = u.done || 0;
        bar.setAttribute("aria-hidden", "true");  // the line says the same in words
        li.appendChild(document.createTextNode(" "));
        li.appendChild(bar);
      }
      list.appendChild(li);
    });
  }
  function poll() {
    if (!box.isConnected) return;
    fetch(box.dataset.paperProgress, { credentials: "same-origin", cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (d) {
        draw(d.uploads || []);
        if (!d.active) { finished.hidden = false; return; }
        setTimeout(poll, document.hidden ? 15000 : 4000);
      })
      .catch(function () {
        var li = document.createElement("li");
        li.textContent = box.dataset.error;
        list.textContent = "";
        list.appendChild(li);
        shown = "";
        setTimeout(poll, 15000);
      });
  }
  setTimeout(poll, 1500);
})();

// Groups of the links per person with a target (anwerbe-links-gruppensoll-konzept.md, Ralf 2026-12-07): the sums,
// bars and states come with the usable counts (app.js fires "value-usable" with surveys.value_links_usable)
document.querySelectorAll("[data-value-usable]").forEach(function (table) {
  table.addEventListener("value-usable", function (e) {
    var soll = e.detail.soll || {}, groups = e.detail.groups || {};
    table.querySelectorAll("[data-soll]").forEach(function (cell) {
      var s = soll[cell.getAttribute("data-soll")];
      cell.classList.remove("is-reached");
      if (!s) { cell.textContent = ""; return; }
      if (s.state === "reached") { cell.textContent = de_en("erreicht", "reached"); cell.classList.add("is-reached"); }
      else if (s.state === "extra") { cell.textContent = de_en("+" + s.n + " für die Gruppe", "+" + s.n + " for the group"); cell.classList.add("is-reached"); }
      else if (s.state === "covered") cell.textContent = de_en("von der Gruppe gedeckt", "covered by the group");
      else cell.textContent = de_en("fehlen " + s.n, s.n + " missing");
    });
    table.querySelectorAll("[data-group-sum]").forEach(function (span) {
      var g = groups[span.getAttribute("data-group-sum")];
      span.textContent = g ? String(g.sum) : "–";
    });
    table.querySelectorAll("[data-group-bar]").forEach(function (bar) {
      var g = groups[bar.getAttribute("data-group-bar")];
      if (!g) return;
      bar.style.setProperty("--pct", g.pct + "%");
      bar.classList.toggle("is-reached", g.state === "reached");
    });
    table.querySelectorAll("[data-group-state]").forEach(function (out) {
      var g = groups[out.getAttribute("data-group-state")];
      if (!g || !g.state) return;
      out.textContent = g.state === "reached" ? de_en("erreicht", "reached") : de_en("fehlen " + g.n, g.n + " missing");
      out.className = "value-state is-" + g.state;
    });
  });
});

// "Links anlegen": a line "Name<Tab or ;>Gruppe" puts the link into that group; the preview says how many links in
// how many groups, and which of them are new (link_groups.add_links reads the lines the same way)
document.querySelectorAll("[data-link-preview]").forEach(function (form) {
  var text = form.querySelector("[data-link-preview-text]"), out = form.querySelector("[data-link-preview-out]");
  var known = JSON.parse(form.getAttribute("data-link-preview") || "[]").map(function (n) { return n.toLowerCase(); });
  if (!text || !out) return;
  function update() {
    var counts = {}, order = [], links = 0;
    text.value.split(/\r?\n/).forEach(function (line) {
      var cut = line.search(/[\t;]/), name = (cut < 0 ? line : line.slice(0, cut)).trim();
      if (!name) return;
      links += 1;
      var group = cut < 0 ? "" : line.slice(cut + 1).split(/[\t;]/)[0].trim();
      if (!group) return;
      var key = group.toLowerCase();
      if (!(key in counts)) { counts[key] = { name: group, n: 0 }; order.push(key); }
      counts[key].n += 1;
    });
    if (!links) { out.hidden = true; return; }
    var parts = order.map(function (key) {
      var g = counts[key];
      return g.name + " (" + g.n + (known.indexOf(key) < 0 ? de_en(", neu", ", new") : "") + ")";
    });
    out.textContent = de_en("Vorschau: " + links + (links === 1 ? " Link" : " Links"), "Preview: " + links + (links === 1 ? " link" : " links")) +
      (order.length ? de_en(" in " + order.length + (order.length === 1 ? " Gruppe" : " Gruppen"), " in " + order.length + (order.length === 1 ? " group" : " groups")) + " · " + parts.join(", ") : "");
    out.hidden = false;
  }
  text.addEventListener("input", update);
});

// "Vorlage übernehmen …" of the panel connection (surveys/_panel_form.html, app/panel/pools.py; 2026-12-11, E1): the
// dialog picks a participant pool and fills the form of the panel connection with what that pool asks for (URL
// parameters, completion links, the completion code). It only fills in: an entry that is there already is replaced
// only after a question, and the form then saves itself as after any other change (a step that can be undone).
(function () {
  var dialog = document.getElementById("pool-template");
  var source = document.querySelector("script[data-pool-templates]");
  var form = document.querySelector("form[data-panel-form]");
  if (!dialog || !source || !form) return;
  var data = JSON.parse(source.textContent), texts = data.texts;
  var pick = dialog.querySelector("[data-pool-pick]");
  function chosen() {
    return data.templates.filter(function (t) { return t.key === pick.value; })[0] || data.templates[0];
  }
  function fill(text, values) {
    return Object.keys(values).reduce(function (out, key) { return out.split("{" + key + "}").join(values[key]); }, text);
  }
  function show() {
    var t = chosen();
    dialog.querySelector("[data-pool-note]").textContent = t.note;
    dialog.querySelectorAll("[data-pool-for]").forEach(function (part) {
      var wanted = part.getAttribute("data-pool-for").split(" ");
      part.hidden = !(wanted.indexOf(t.key) >= 0 || (wanted.indexOf("code") >= 0 && t.code) || (wanted.indexOf("link") >= 0 && t.link));
    });
  }
  pick.addEventListener("change", show);
  show();

  function paramRow(name) {
    var rows = form.querySelectorAll("[data-param-rows] [data-row]");
    for (var i = 0; i < rows.length; i++) {
      var field = rows[i].querySelector('input[name="param_name"]');
      if (field && field.value.trim() === name) return rows[i];
    }
    return null;
  }
  function newParamRow() {
    var template = form.querySelector("[data-param-rows] template[data-row-template]");
    var holder = document.createElement("tbody");
    holder.innerHTML = template.innerHTML;
    var row = holder.firstElementChild;
    template.parentNode.insertBefore(row, template);
    return row;
  }
  function linkField(outcome) { return form.querySelector('input[name="redirect_' + outcome + '"]'); }
  function showLink(outcome) {
    var row = form.querySelector('[data-link-row="' + outcome + '"]');
    if (!row) return;
    row.hidden = false;
    var mode = row.querySelector(".link-mode");
    if (mode) mode.hidden = false;
    var option = form.querySelector('[data-link-pick] option[value="' + outcome + '"]');
    if (option) option.remove();
    var picker = form.querySelector("[data-link-pick]");
    if (picker && !picker.options.length) picker.closest(".link-add").hidden = true;
  }

  // [{label, apply()}]: what the template sets, and which of it would replace something else
  function changes(t) {
    var out = [];
    t.params.forEach(function (p) {
      var row = paramRow(p.name);
      var mode = row ? row.querySelector('select[name="param_mode"]') : null;
      var required = row ? row.querySelector('select[name="param_required"]') : null;
      var wantRequired = p.required ? "1" : "0";
      var same = row && mode.value === p.mode && required.value === wantRequired;
      if (same) return;
      out.push({ replaces: !!row, label: fill(texts.param, { name: p.name }), apply: function () {
        var r = row || newParamRow();
        r.querySelector('input[name="param_name"]').value = p.name;
        r.querySelector('select[name="param_mode"]').value = p.mode;
        r.querySelector('select[name="param_required"]').value = wantRequired;
      } });
    });
    Object.keys(t.links).forEach(function (outcome) {
      var code = (dialog.querySelector('[name="pool_code_' + outcome + '"]') || {}).value || "";
      if (!code.trim()) return;  // without the provider's code there is no link to set
      var url = t.links[outcome] + encodeURIComponent(code.trim()), field = linkField(outcome);
      if (!field || field.value.trim() === url) return;
      out.push({ replaces: !!field.value.trim(), label: fill(texts.link, { o: field.closest("label").firstChild.textContent.trim() }),
        apply: function () { field.value = url; showLink(outcome); } });
    });
    if (t.code) {
      var code = dialog.querySelector('[name="pool_code"]').value.trim(), own = form.querySelector('input[name="completion_code"]');
      if (code && own && own.value.trim() !== code) {
        out.push({ replaces: !!own.value.trim(), label: texts.code, apply: function () { own.value = code; } });
      }
    }
    if (t.link) {
      var link = dialog.querySelector('[name="pool_link"]').value.trim(), done = linkField("completed");
      if (link && done && done.value.trim() !== link) {
        out.push({ replaces: !!done.value.trim(), label: fill(texts.link, { o: done.closest("label").firstChild.textContent.trim() }),
          apply: function () { done.value = link; showLink("completed"); } });
      }
    }
    return out;
  }

  dialog.querySelector("[data-pool-apply]").addEventListener("click", function () {
    var t = chosen(), todo = changes(t);
    var replacing = todo.filter(function (c) { return c.replaces; });
    var asked = replacing.length ? window.askConfirm({
      title: texts.replace, ok: texts.ok,
      note: fill(texts.replace_note, { fields: replacing.map(function (c) { return c.label; }).join(", ") })
    }) : Promise.resolve(true);
    asked.then(function (yes) {
      // without a yes only what is still empty is filled in
      var applied = todo.filter(function (c) { return yes || !c.replaces; });
      applied.forEach(function (c) { c.apply(); });
      dialog.close();
      if (t.code && !dialog.querySelector('[name="pool_code"]').value.trim()) {
        var own = form.querySelector('input[name="completion_code"]');
        if (own) own.focus();  // the code still has to come from the provider
      }
      if (!applied.length) return;
      form.dispatchEvent(new Event("input"));  // the form saves itself (app.js, autosave): one step to undo
      flash(fill(texts.done, { name: t.name }), "success");
    });
  });
})();
