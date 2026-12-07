// The function search in the header (app/find.py, base.html; Funktionssuche 2026-12-07): Ctrl+K / ⌘ K everywhere,
// "/" outside fields, or the button "Suchen" opens a dialog that finds pages, tabs, settings blocks and elements, the
// person's surveys, the constructs of the Konstrukte page and the questions of the open survey. The list comes from the server the first time the dialog
// opens on a page (E6) and is matched here (E7). A picked function (never a survey, a construct or a question) is counted for the
// organisation; the target is opened with "#find=<key>", which the part at the end of this file reads on that page.
// Outside a survey a function of a survey ("p") asks next for the survey to open it in: the field stays, its list shows
// the person's surveys that have the function (find/targets), Enter opens it there, Esc goes back to the first list.
(function () {
  "use strict";
  var dialog = document.querySelector("[data-find-dialog]");
  var opener = document.querySelector("[data-find-open]");
  var mac = /Mac|iPhone|iPad/i.test((navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || "");
  var reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var mod = mac ? "⌘" : de_en("Strg", "Ctrl");
  revealOnLoad();
  if (!dialog || !opener) return;
  if (mac) {  // the magnifier's title names the key of a Mac
    opener.title = de_en("Suchen (⌘ K)", "Search (⌘ K)");
    opener.setAttribute("aria-label", opener.title);
  }

  var sprite = (function () {
    var use = document.querySelector("svg.icon use");
    return use ? (use.getAttribute("href") || "").split("#")[0] : "";
  })();
  var url = dialog.getAttribute("data-url").replace(/index$/, "");  // /find/: index, questions, constructs, pick
  dialog.innerHTML = '<div class="find-head"><span class="find-head-icon">' + icon("search", 22) + "</span>" +
    '<input type="text" class="find-input" data-find-input role="combobox" aria-expanded="false" aria-controls="find-list"' +
    ' aria-autocomplete="list" autocomplete="off" spellcheck="false" placeholder="' + esc(dialog.getAttribute("data-placeholder")) +
    '" aria-label="' + esc(de_en("Suchen", "Search")) + '">' +
    '<button type="button" class="button button-secondary button-small find-close" data-find-close>' + esc(de_en("Schließen", "Close")) +
    '</button></div><div class="find-list" id="find-list" role="listbox" aria-label="' + esc(de_en("Treffer", "Results")) +
    '" data-find-list></div><p class="visually-hidden" role="status" aria-live="polite" data-find-status></p>' +
    '<p class="find-foot" aria-hidden="true">' + keys(mod + " K", de_en("öffnen", "open")) +
    keys("↑ ↓", de_en("wählen", "choose")) + keys("Enter", de_en("öffnen", "open")) +
    keys(mod + " Enter", de_en("neuer Tab", "new tab")) + '<span><kbd>Esc</kbd><span data-find-esc>' + esc(de_en("schließen", "close")) + "</span></span></p>";
  var input = dialog.querySelector("[data-find-input]");
  var list = dialog.querySelector("[data-find-list]");
  var status = dialog.querySelector("[data-find-status]");
  var escWord = dialog.querySelector("[data-find-esc]");
  var GROUPS = ["page", "tab", "block", "element", "survey", "construct", "question"];
  var FUNCTIONS = { page: 1, tab: 1, block: 1, element: 1 };
  var HEADS = { page: de_en("Seiten", "Pages"), tab: de_en("Reiter", "Tabs"), block: de_en("Blöcke", "Blocks"),
    element: de_en("Elemente", "Elements"), survey: de_en("Befragungen", "Surveys"),
    construct: de_en("Konstrukte", "Constructs"), question: de_en("Fragen", "Questions") };
  var TYPES = { page: de_en("Seite", "Page"), tab: de_en("Reiter", "Tab"), block: de_en("Block", "Block"),
    element: de_en("Element", "element"), survey: de_en("Befragung", "Survey"),
    construct: de_en("Konstrukt", "Construct"), question: de_en("Frage", "Question") };
  var PER_GROUP = 3, STEP_ROWS = 10;
  var entries = null, top = [], start = true, loading = null, shown = [], active = -1, opened = {}, leaving = false;
  var step = null, targets = {};  // the second step: { fn: the function picked, query: what the field held, list }
  var placeholder = dialog.getAttribute("data-placeholder");

  // ---- matching (E7): case and umlauts folded (ä = ae = a, ß = ss), word starts, one typo from 5 letters on ----
  function fold(text) {
    return String(text || "").toLowerCase().replace(/ß/g, "ss").replace(/ä/g, "a").replace(/ö/g, "o").replace(/ü/g, "u")
      .normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/ae/g, "a").replace(/oe/g, "o").replace(/ue/g, "u");
  }
  function words(text) { return fold(text).split(/[^a-z0-9]+/).filter(Boolean); }
  function oneEdit(a, b) {  // a and b differ by at most one letter changed, added or dropped
    if (Math.abs(a.length - b.length) > 1) return false;
    var i = 0, j = 0, edits = 0;
    while (i < a.length && j < b.length) {
      if (a[i] === b[j]) { i++; j++; continue; }
      if (++edits > 1) return false;
      if (a.length > b.length) i++;
      else if (a.length < b.length) j++;
      else { i++; j++; }
    }
    return edits + (a.length - i) + (b.length - j) <= 1;
  }
  // the quality of one query word in a text: 1 a word of it starts so, 2 it is inside, 3 one typo, 0 not found
  function wordScore(token, text, textWords) {
    if (textWords.some(function (w) { return w.indexOf(token) === 0; })) return 1;
    if (text.indexOf(token) >= 0) return 2;
    if (token.length >= 5 && textWords.some(function (w) {
      return oneEdit(token, w.slice(0, token.length)) || oneEdit(token, w.slice(0, token.length + 1)) || oneEdit(token, w);
    })) return 3;
    return 0;
  }
  // every word of the query in one text: the worst word quality, or 0
  function allIn(tokens, text, textWords) {
    var worst = 0, s;
    for (var i = 0; i < tokens.length; i++) {
      s = wordScore(tokens[i], text, textWords);
      if (!s) return 0;
      worst = Math.max(worst, s);
    }
    return worst;
  }
  // the rank of an entry for the query (lower is better), or null: every word of the query has to be found. An entry
  // found only in the wording of its items ("x", constructs) ranks after the others and keeps that text in e._hit
  function score(e, query, tokens) {
    e._hit = "";
    var s = ownScore(e, query, tokens);
    if (s != null || !e.x) return s;
    var lists = e._x || (e._x = e.x.map(function (t) { return [fold(t), words(t)]; }));
    for (var i = 0; i < lists.length; i++) {
      s = allIn(tokens, lists[i][0], lists[i][1]);
      if (s) { e._hit = e.x[i]; return s + 1; }
    }
    return null;
  }
  function ownScore(e, query, tokens) {
    var title = e._t || (e._t = fold(e.t)), titleWords = e._tw || (e._tw = words(e.t));
    var all = e._a || (e._a = fold(e.t + " " + e.s)), allWords = e._aw || (e._aw = words(e.t + " " + e.s));
    if (title.indexOf(query) === 0) return 0;
    var worst = 0, i, s;
    for (i = 0; i < tokens.length; i++) {
      s = wordScore(tokens[i], title, titleWords) || wordScore(tokens[i], all, allWords);
      if (!s) { worst = -1; break; }
      worst = Math.max(worst, s);
    }
    if (worst > 0) return worst;
    if (!e.o) return null;  // the other language: a fallback after the page's own (E7)
    worst = allIn(tokens, e._o || (e._o = fold(e.o)), e._ow || (e._ow = words(e.o)));
    return worst ? worst + 0.5 : null;
  }

  // ---- the list ----
  function load() {
    if (entries) return Promise.resolve();
    if (loading) return loading;
    var survey = dialog.getAttribute("data-survey"), q = survey ? "?survey=" + encodeURIComponent(survey) : "";
    function get(url) {
      return fetch(url + q, { credentials: "same-origin", headers: { Accept: "application/json" } })
        .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); });
    }
    var parts = [get(url + "index")];
    // the questions only on a page of a survey, and only now that the dialog opens there (lazily)
    function none() { return { entries: [] }; }
    parts.push(get(url + "constructs").catch(none));
    parts.push(survey ? get(url + "questions").catch(none) : none());
    loading = Promise.all(parts).then(function (got) {
      entries = got[0].entries.concat(got[1].entries, got[2].entries);
      top = got[0].top || [];
      start = !!got[0].start;
    }).catch(function () {
      loading = null;
      list.innerHTML = '<p class="find-empty">' + esc(de_en("Die Suche ist gerade nicht erreichbar.", "The search cannot be reached right now.")) + "</p>";
    });
    return loading;
  }

  function results(query) {
    var q = fold(query).trim(), tokens = q.split(/\s+/).filter(Boolean), byGroup = {};
    if (step) return { step: stepResults(q, tokens), tokens: tokens };
    if (!q) {  // the empty field: the most picked entries or the start list (E11)
      var byKey = {};
      entries.forEach(function (e) { if (FUNCTIONS[e.g] && !byKey[e.k]) byKey[e.k] = e; });
      return { top: top.map(function (k) { return byKey[k]; }).filter(Boolean) };
    }
    entries.forEach(function (e) {
      var s = score(e, q, tokens);
      if (s == null) return;
      (byGroup[e.g] = byGroup[e.g] || []).push({ e: e, s: s });
    });
    GROUPS.forEach(function (g) {
      if (!byGroup[g]) return;
      byGroup[g].sort(function (a, b) {  // match quality, then picks (functions) or the last changed (content)
        return a.s - b.s || (b.e.c || 0) - (a.e.c || 0) || (a.e.r || 0) - (b.e.r || 0) || a.e.t.localeCompare(b.e.t);
      });
    });
    return { groups: byGroup, tokens: tokens };
  }

  // the surveys of the second step that match the field, the last changed first
  function stepResults(q, tokens) {
    if (!step.list) return null;
    var found = [];
    step.list.forEach(function (e) {
      var s = q ? score(e, q, tokens) : 0;
      if (s != null) found.push({ e: e, s: s });
    });
    return found.sort(function (a, b) { return a.s - b.s || (a.e.r || 0) - (b.e.r || 0); });
  }

  function icon(name, size) {
    size = size || 18;
    return '<svg class="icon" width="' + size + '" height="' + size + '" aria-hidden="true"><use href="' + esc(sprite + "#" + name) + '"/></svg>';
  }
  // the title with the found part in bold (E8): the umlauts and ß of the text match their folded query
  function pattern(tokens) {
    var parts = tokens.map(function (t) {
      return t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/ss/g, "(?:ss|\u00df)").replace(/a/g, "(?:ae|\u00e4|a)")
        .replace(/o/g, "(?:oe|\u00f6|o)").replace(/u/g, "(?:ue|\u00fc|u)");
    });
    try { return new RegExp("(" + parts.join("|") + ")", "gi"); } catch (err) { return null; }
  }
  // a long item text from shortly before its first found word, so that the word stays in view
  function snippet(text, tokens) {
    var re = pattern(tokens), m = re && re.exec(text);
    if (!m || m.index < 40) return text;
    var from = text.lastIndexOf(" ", m.index - 30);
    return "…" + text.slice(from < 0 ? m.index - 30 : from + 1);
  }
  function marked(title, tokens) {
    if (!tokens || !tokens.length) return esc(title);
    var re = pattern(tokens);
    if (!re) return esc(title);
    var out = "", last = 0, m;
    while ((m = re.exec(title)) && m[0]) {
      out += esc(title.slice(last, m.index)) + "<strong>" + esc(m[0]) + "</strong>";
      last = m.index + m[0].length;
    }
    return out + esc(title.slice(last));
  }

  function row(e, tokens) {
    var i = shown.length;
    shown.push({ e: e });
    return '<div class="find-row" role="option" id="find-opt-' + i + '" data-index="' + i + '" aria-selected="false">' +
      '<span class="find-row-icon">' + icon(e.i || "grid") + "</span>" +
      '<span class="find-row-text"><span class="find-row-title">' + marked(e.t, tokens) + "</span>" +
      (e._hit ? '<span class="find-row-where">' + marked(snippet(e._hit, tokens), tokens) + "</span>"
        : e.w ? '<span class="find-row-where">' + esc(e.w) + "</span>" : "") + "</span>" +
      '<span class="find-row-type">' + esc(TYPES[e.g] || "") + "</span></div>";
  }
  function moreRow(g, n) {
    var i = shown.length;
    shown.push({ more: g });
    return '<div class="find-row find-more" role="option" id="find-opt-' + i + '" data-index="' + i + '" aria-selected="false">' +
      esc(de_en("{n} weitere zeigen", "show {n} more").replace("{n}", n)) + "</div>";
  }
  function head(text, id) {
    return '<div class="find-group-head" role="presentation" id="' + id + '">' + esc(text) + "</div>";
  }

  function render() {
    escWord.textContent = step ? de_en("zurück", "back") : de_en("schließen", "close");  // the foot: Esc in step 2 goes back
    if (!entries) return;
    var r = results(input.value), html = "", count = 0;
    shown = [];
    if (r.step !== undefined) {
      renderStep(r);
      return;
    }
    if (r.top) {
      if (r.top.length) html += head(start ? de_en("Zum Einstieg", "To start with") : de_en("Häufig gewählt", "Often picked"), "find-h-top") +
        '<div role="group" aria-labelledby="find-h-top">' + r.top.map(function (e) { return row(e); }).join("") + "</div>";
      count = r.top.length;
    } else {
      GROUPS.forEach(function (g) {
        var found = r.groups[g];
        if (!found) return;
        var limit = opened[g] ? found.length : PER_GROUP;
        html += head(HEADS[g], "find-h-" + g) + '<div role="group" aria-labelledby="find-h-' + g + '">' +
          found.slice(0, limit).map(function (f) { return row(f.e, r.tokens); }).join("") +
          (found.length > limit ? moreRow(g, found.length - limit) : "") + "</div>";
        count += found.length;
      });
      if (!count) html = '<p class="find-empty">' + esc(de_en("Nichts gefunden.", "Nothing found.")) + "</p>";
    }
    list.innerHTML = html;
    input.setAttribute("aria-expanded", shown.length ? "true" : "false");
    status.textContent = r.top ? "" : de_en("{n} Treffer", "{n} results").replace("{n}", count);
    select(shown.length ? Math.min(Math.max(active, 0), shown.length - 1) : -1);
  }

  function renderStep(r) {
    var html, limit = opened.survey ? Infinity : STEP_ROWS;
    if (!r.step) {
      html = '<p class="find-empty">' + esc(de_en("Wird geladen …", "Loading …")) + "</p>";
    } else {
      html = head(step.fn.t + " · " + de_en("in welcher Befragung?", "in which survey?") + " " +
        de_en("(Esc: zurück)", "(Esc: back)"), "find-h-step");
      if (r.step.length) {
        html += '<div role="group" aria-labelledby="find-h-step">' +
          r.step.slice(0, limit).map(function (f) { return row(f.e, r.tokens); }).join("") +
          (r.step.length > limit ? moreRow("survey", r.step.length - limit) : "") + "</div>";
      } else {
        html += '<p class="find-empty">' + esc(step.list.length ? de_en("Nichts gefunden.", "Nothing found.")
          : de_en("Keine Ihrer Befragungen hat diese Funktion.", "None of your surveys has this function.")) + "</p>";
      }
    }
    list.innerHTML = html;
    input.setAttribute("aria-expanded", shown.length ? "true" : "false");
    status.textContent = r.step ? de_en("{n} Befragungen", "{n} surveys").replace("{n}", r.step.length) : "";
    select(shown.length ? Math.min(Math.max(active, 0), shown.length - 1) : -1);
  }

  // a function of a survey picked outside one: the same field now chooses the survey (Ralf 2026-12-07); the list
  // comes from the server, which offers only surveys the person may open it in. Never opened by itself, also with one
  function toStep(fn) {
    step = { fn: fn, query: input.value, list: targets[fn.k] || null };
    input.value = "";
    input.setAttribute("placeholder", de_en("Befragung wählen …", "Choose a survey …"));
    active = 0;
    opened = {};
    render();
    input.focus();
    if (step.list) return;
    fetch(url + "targets?key=" + encodeURIComponent(fn.k), { credentials: "same-origin", headers: { Accept: "application/json" } })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (got) {
        targets[fn.k] = got.entries;
        if (step && step.fn === fn) { step.list = got.entries; render(); }
      })
      .catch(function () {
        if (step && step.fn === fn) list.innerHTML = '<p class="find-empty">' + esc(de_en("Die Suche ist gerade nicht erreichbar.", "The search cannot be reached right now.")) + "</p>";
      });
  }
  function back() {  // Esc in the second step: the first list with what was typed before
    input.value = step.query;
    step = null;
    input.setAttribute("placeholder", placeholder);
    active = 0;
    opened = {};
    render();
    input.focus();
  }

  function select(i) {
    var old = list.querySelector('[aria-selected="true"]');
    if (old) old.setAttribute("aria-selected", "false");
    active = i;
    if (i < 0) { input.removeAttribute("aria-activedescendant"); return; }
    var el = document.getElementById("find-opt-" + i);
    el.setAttribute("aria-selected", "true");
    input.setAttribute("aria-activedescendant", el.id);
    el.scrollIntoView({ block: "nearest" });
  }

  function count(key) {  // a function only (E10): the key in the form body, never in the address
    var body = new FormData();
    body.append("key", key);
    body.append("csrf_token", csrfToken() || "");
    try {
      fetch(url + "pick", { method: "POST", body: body, credentials: "same-origin", keepalive: true })
        .catch(function () { /* a lost count changes nothing for the person */ });
    } catch (err) { /* old browsers without keepalive: the page opens anyway */ }
  }

  function choose(i, newTab) {
    var item = shown[i];
    if (!item) return;
    if (item.more) { opened[item.more] = true; render(); select(Math.min(i, shown.length - 1)); return; }
    var e = item.e;
    if (e.p && !step) { toStep(e); return; }
    if (step) count(step.fn.k);  // the function, counted once the survey is chosen; never the survey
    else if (FUNCTIONS[e.g]) count(e.k);
    if (newTab) { window.open(e.u, "_blank", "noopener"); return; }
    leaving = true;  // the focus goes to the target, not back to the button
    dialog.close();
    var target = new URL(e.u, location.href);
    if (target.pathname === location.pathname && target.search === location.search && target.hash) {
      history.replaceState(null, "", target.hash);
      reveal();  // the same page: no load, so the part below is called here
    } else {
      location.href = e.u;
    }
  }

  function open() {
    if (dialog.open) { input.focus(); return; }
    step = null;
    input.setAttribute("placeholder", placeholder);
    input.value = "";
    active = -1;
    opened = {};
    if (!entries) list.innerHTML = '<p class="find-empty">' + esc(de_en("Wird geladen …", "Loading …")) + "</p>";
    dialog.showModal();
    input.focus();
    load().then(render);
  }

  opener.addEventListener("click", open);
  dialog.querySelector("[data-find-close]").addEventListener("click", function () { dialog.close(); });
  dialog.addEventListener("click", function (e) { if (e.target === dialog) dialog.close(); });  // the dimmed backdrop
  dialog.addEventListener("cancel", function (e) {  // Esc where the field did not see it
    if (step) { e.preventDefault(); back(); }
  });
  dialog.addEventListener("close", function () {
    if (!leaving) opener.focus();
    leaving = false;
  });
  input.addEventListener("input", function () { opened = {}; active = 0; render(); });
  input.addEventListener("keydown", function (e) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!shown.length) return;
      select((active + (e.key === "ArrowDown" ? 1 : shown.length - 1)) % shown.length);
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (active >= 0) choose(active, e.ctrlKey || e.metaKey);
    } else if (e.key === "Escape" && step) {
      e.preventDefault();
      e.stopPropagation();
      back();
    }
  });
  list.addEventListener("mousemove", function (e) {
    var r = e.target.closest && e.target.closest(".find-row");
    if (r && +r.getAttribute("data-index") !== active) select(+r.getAttribute("data-index"));
  });
  list.addEventListener("click", function (e) {
    var r = e.target.closest && e.target.closest(".find-row");
    if (r) choose(+r.getAttribute("data-index"), e.ctrlKey || e.metaKey);
  });
  // Ctrl+K / ⌘ K everywhere, also inside a field; "/" only where it types nothing (E1)
  document.addEventListener("keydown", function (e) {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && (e.key === "k" || e.key === "K")) {
      e.preventDefault();
      open();
      return;
    }
    if (e.key !== "/" || e.ctrlKey || e.metaKey || e.altKey || dialog.open) return;
    var t = e.target;
    if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
    if (document.querySelector("dialog[open]")) return;  // another dialog is open
    e.preventDefault();
    open();
  });

  // ---- the page a result opened: "#find=<key>" unfolds the settings block, scrolls to the control, the palette
  // entry or the element and outlines it briefly (E12) ----
  function revealOnLoad() {
    if (/^#find=/.test(location.hash)) {
      if (document.readyState === "complete") reveal();
      else window.addEventListener("load", reveal);
    }
    window.addEventListener("hashchange", function () { if (/^#find=/.test(location.hash)) reveal(); });
  }
  function reveal() {
    var key = safeDecode(location.hash.replace(/^#find=/, ""));
    var kind = key.split(":")[0], name = key.slice(kind.length + 1), el = null, keep = "";
    if (kind === "block") {
      el = document.getElementById(name.split(":").pop());
      keep = el ? "#" + el.id : "";
    } else if (kind === "mark") {
      el = document.querySelector('[data-find="' + cssEscape(name) + '"]');
    } else if (kind === "type") {
      var add = document.querySelector('.palette-add[data-type="' + cssEscape(name) + '"]');
      el = add && (add.closest(".palette-row") || add);
      if (add) {  // the palette group may be folded, and its search may hide the row
        var search = document.querySelector("[data-palette-search]");
        if (search && search.value) { search.value = ""; search.dispatchEvent(new Event("input", { bubbles: true })); }
      }
    } else if (kind === "item") {
      el = document.getElementById("item-" + name);
      keep = el ? "#" + el.id : "";
    }
    history.replaceState(null, "", location.pathname + location.search + keep);
    if (!el) return;
    for (var d = el.closest("details"); d; d = d.parentElement && d.parentElement.closest("details")) d.open = true;
    if (el.tagName === "DETAILS") el.open = true;
    el.scrollIntoView({ block: "center", behavior: reduced ? "auto" : "smooth" });
    var focusable = el.matches("button, a[href], input, select, textarea") ? el : (kind === "type" ? el.querySelector(".palette-add") : null);
    if (focusable) focusable.focus({ preventScroll: true });
    if (reduced) return;  // no flash under reduced motion (E12)
    el.classList.add("find-flash");
    setTimeout(function () { el.classList.remove("find-flash"); }, 2000);
  }
  function keys(key, word) {  // one key of the dialog's foot: the key as a chip, then what it does
    return "<span><kbd>" + esc(key) + "</kbd>" + esc(word) + "</span>";
  }
  function cssEscape(text) { return window.CSS && CSS.escape ? CSS.escape(text) : String(text).replace(/["\\]/g, "\\$&"); }
})();
