// The coding view of one interview (app/transcript_coding/view.py, templates/transcript_coding/code.html): draws the
// transcript with its coded passages, turns a marked passage into offsets in the transcript, offers the categories to
// assign (filter, the person's keys 1-9, Enter, a new category on the spot) and shows what a coded passage
// carries. The server widens a passage to whole words and stores it; the page draws it anew from the answer.
// data.readonly (a member with the role "Lesen"): marking opens nothing, nothing is dragged, and a coded passage shows
// its categories and memos without a step to take (the server refuses every such request anyway).
(function () {
  var root = document.querySelector("[data-tc-code]");
  var dataEl = document.getElementById("tc-data");
  if (!root || !dataEl) return;
  var data = JSON.parse(dataEl.textContent);
  var text = data.text, codings = data.codings, cats = data.categories, sugg = data.suggestions || [];
  var anchors = data.anchors || {}, editable = data.editable || {}, examples = data.examples || {};
  var box = root.querySelector("[data-tc-text]"), side = root.querySelector("[data-tc-side]");
  var pop = document.querySelector("[data-tc-pop]"), info = document.querySelector("[data-tc-info]");
  var filter = pop.querySelector("[data-tc-filter]"), list = pop.querySelector("[data-tc-list]");
  var preview = pop.querySelector("[data-tc-preview]");
  var quickDialog = document.querySelector("[data-tc-quick-dialog]"), quick = quickDialog.querySelector("[data-tc-quick]");
  var status = document.querySelector("[data-tc-status]");
  var pending = null, created = false;  // the marked passage while the dialog "Neue Kategorie" is open
  var csrf = root.getAttribute("data-csrf"), base = root.getAttribute("data-base-url");
  var PALETTE = ["#8A4B14", "#2957A4", "#1F6B2A", "#7A3FD1", "#B3261E", "#0B6E86", "#7A5B00"];
  var keyMap = data.keys || {};
  var readonly = !!data.readonly;
  var marks = data.marks || [];  // passages printed bold by hand (Ralf 2026-11-07)
  // a speaker mark at the start of a line, as the transcription writes it ("I:", "B:", "B2:", "Interviewer:"): bold
  var SPEAKER = /^(\s*)([A-ZÄÖÜ][A-Za-zÄÖÜäöüß]{0,15}\d{0,2}:)/;  // the person's keys 1 to 9: {"1": category id}, kept on the server (feedback 2026-11-06)
  var selection = null;  // {start, end} of the marked passage
  var recoding = null;  // the coded passage that "Andere Kategorie …" moves (the list then chooses its new category)
  var dragging = null;  // what is dragged onto a category of the side: {kind: "mark", m} or {kind: "coding", coding}
  var popTitle = pop.querySelector("[data-tc-pop-title]");

  function catOf(id) { return cats.filter(function (c) { return c.id === id; })[0]; }
  function colour(cat) {
    if (!cat) return PALETTE[0];
    if (cat.colour) return cat.colour;
    var i = cats.indexOf(cat);
    return PALETTE[(i < 0 ? 0 : i) % PALETTE.length];
  }
  function label(cat) { return cat.parent ? cat.parent + " › " + cat.name : cat.name; }
  function say(msg) { if (status) status.textContent = msg; }
  function keyOf(c) {
    for (var k in keyMap) if (Object.prototype.hasOwnProperty.call(keyMap, k) && keyMap[k] === c.id) return k;
    return "";
  }
  function post(url, body) {
    return fetch(url, { method: "POST", credentials: "same-origin",
                        headers: { "Content-Type": "application/json", "X-CSRFToken": csrf, "X-Requested-With": "fetch" },
                        body: JSON.stringify(body || {}) })
      .then(function (r) { return r.json().catch(function () { return { ok: false }; }); },
            // no connection: an answer like the server's, so every caller says it and frees its buttons (UI/UX audit
            // 2026-10-29, WQ-10); whether it arrived is open, the list of codings shows it after a reload
            function () {
              return { ok: false, network: true,
                       error: de_en("Nicht gespeichert: Verbindung unterbrochen. Bitte erneut versuchen.",
                                    "Not saved: the connection broke off. Please try again.") };
            });
  }

  // --- drawing --------------------------------------------------------------------------------------------------
  function draw() {
    var cuts = {};
    var pos = 0;
    var speakers = [];
    text.split("\n").forEach(function (line) {
      cuts[pos] = 1; cuts[pos + line.length] = 1;
      var m = SPEAKER.exec(line);
      if (m) {
        var a = pos + m[1].length, b = a + m[2].length;
        cuts[a] = 1; cuts[b] = 1;
        speakers.push([a, b]);
      }
      pos += line.length + 1;
    });
    codings.concat(sugg, marks).forEach(function (c) { cuts[c.start] = 1; cuts[c.end] = 1; });
    var points = Object.keys(cuts).map(Number).sort(function (a, b) { return a - b; });
    box.textContent = "";
    var start = 0;
    text.split("\n").forEach(function (line, i) {
      var p = document.createElement("p"), end = start + line.length;
      // the paragraph number ("Pos." as in MAXQDA and the Excel export) in the margin: drawn by CSS from data-pos,
      // so it is no text of the transcript and cannot be marked
      if ((data.pos || [])[i]) p.setAttribute("data-pos", data.pos[i]);
      if (!line.length) p.appendChild(document.createElement("br"));
      var bounds = points.filter(function (x) { return x > start && x < end; });
      var edges = [start].concat(bounds, [end]);
      for (var i = 0; i < edges.length - 1; i++) {
        var s = edges[i], e = edges[i + 1];
        if (e <= s) continue;
        var span = document.createElement("span");
        span.textContent = text.slice(s, e);
        span.setAttribute("data-s", s);
        var here = codings.filter(function (c) { return c.start <= s && c.end >= e; });
        if (here.length) {
          var first = catOf(here[0].cat), last = catOf(here[here.length - 1].cat);
          span.className = "tc-hl" + (here.length > 1 ? " tc-hl-more" : "");
          span.style.setProperty("--tc", colour(first));
          span.style.setProperty("--tc2", colour(last));
          span.setAttribute("data-codings", here.map(function (c) { return c.id; }).join(" "));
          span.title = here.map(function (c) { var k = catOf(c.cat); return k ? k.name : ""; }).join(", ");
          span.tabIndex = 0;
        }
        if (speakers.some(function (r) { return r[0] <= s && r[1] >= e; })) span.classList.add("tc-speaker");
        var hereM = marks.filter(function (k) { return k.start <= s && k.end >= e; });
        if (hereM.length) {
          span.classList.add("tc-bold");
          span.setAttribute("data-marks", hereM.map(function (k) { return k.id; }).join(" "));
          if (!here.length) span.tabIndex = 0;
        }
        // AI suggestions not taken yet: dashed, in the colour of their category (app/transcript_coding/ai.py)
        var hereS = sugg.filter(function (c) { return c.start <= s && c.end >= e; });
        if (hereS.length) {
          span.classList.add("tc-sug");
          if (!here.length) span.classList.add("tc-hl");
          span.style.setProperty("--ts", colour(catOf(hereS[0].cat)));
          span.setAttribute("data-sugg", hereS.map(function (c) { return c.id; }).join(" "));
          span.tabIndex = 0;
        }
        p.appendChild(span);
      }
      box.appendChild(p);
      start = end + 1;
    });
    var n = document.querySelector("[data-tc-count]");
    if (n) n.textContent = codings.length;
    drawSide();
    drawGrips();
  }

  // what a category says (definition, delimitation, anchor example with its place): in the preview of the list and
  // below a category of the side (Ralf 2026-10-30, "beides")
  function about(c, el) {
    el.textContent = "";
    function part(title, text, extra) {
      var p = document.createElement("p");
      var b = document.createElement("strong");
      b.textContent = title + " ";
      p.appendChild(b);
      p.appendChild(document.createTextNode(text));
      if (extra) { var m = document.createElement("span"); m.className = "muted"; m.textContent = " (" + extra + ")"; p.appendChild(m); }
      el.appendChild(p);
    }
    if (c.definition) part(de_en("Definition:", "Definition:"), c.definition);
    if (c.delimitation) part(de_en("Abgrenzung:", "Delimitation:"), c.delimitation);
    if (c.anchor && c.anchor.quote) part(de_en("Ankerbeispiel:", "Anchor example:"), de_en("„", "“") + c.anchor.quote + de_en("“", "”"), c.anchor.where);
    if (!el.childNodes.length) {
      var none = document.createElement("p");
      none.className = "muted";
      none.textContent = de_en("Noch ohne Definition.", "No definition yet.");
      el.appendChild(none);
    }
  }

  // --- the side: the category system as a tree (feedback 2026-11-06) ---------------------------------------------
  // folds (kept in this browser per analysis), search by name or number, "Alle / Meine"; a click on a category shows
  // what it says and its passages, this interview first, each opening its interview at the passage
  var aside = root.querySelector(".tc-side");
  var search = aside ? aside.querySelector("[data-tc-search]") : null;
  var FOLD_KEY = "tc-fold-" + root.getAttribute("data-project"), MINE_KEY = "tc-mine-" + root.getAttribute("data-project");
  var sprite = (root.getAttribute("data-icon-info") || "").replace(/#info$/, "");
  function stored(key, fallback) {
    try { var v = JSON.parse(localStorage.getItem(key) || "null"); return v === null ? fallback : v; } catch (e) { return fallback; }
  }
  function store(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* only a convenience */ } }
  var folded = stored(FOLD_KEY, null);  // ids folded; on the first visit every main category is folded
  var onlyMine = !!stored(MINE_KEY, false);
  var sideOpen = null;  // the category whose text and passages are open (one at a time; stays open when drawn anew)
  var spotCache = {};

  function icon(name, size) {
    var svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "icon");
    svg.setAttribute("width", size || 14);
    svg.setAttribute("height", size || 14);
    svg.setAttribute("aria-hidden", "true");
    var use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", sprite + "#" + name);
    svg.appendChild(use);
    return svg;
  }
  function parentOf(c) { return c.kind === "sub" ? catOf(c.parent_id) : null; }
  function kidsOf(c) { return cats.filter(function (k) { return k.kind === "sub" && k.parent_id === c.id; }); }
  // the passages of a category and everything below it (a main category shows the sum)
  function total(c) { return kidsOf(c).reduce(function (sum, k) { return sum + total(k); }, c.n || 0); }
  function mainOf(c) { var p = c; while (p && p.kind === "sub") p = parentOf(p) || null; return p || c; }
  // the colour of a category's tint: its own, else the one of its main category
  function tint(c) { return colour(c.colour ? c : mainOf(c)); }
  // what a query finds: a name containing it, or a number ("3.1" finds 3.1 and everything below it)
  function hit(c, q) {
    if (!q) return true;
    if (/^\d+(\.\d*)*$/.test(q)) { var n = c.num || ""; var bare = q.replace(/\.$/, ""); return n === bare || n.indexOf(bare + ".") === 0; }
    return c.name.toLowerCase().indexOf(q) >= 0;
  }
  // the categories to show and those only shown as the place a shown one hangs (greyed)
  function sideView(q, mineOnly) {
    var wanted = {}, context = {};
    cats.forEach(function (c) {
      if (!hit(c, q) || (mineOnly && !c.mine)) return;
      wanted[c.id] = true;
      for (var p = parentOf(c); p; p = parentOf(p)) if (!wanted[p.id]) context[p.id] = true;
    });
    Object.keys(wanted).forEach(function (id) { delete context[id]; });
    return { wanted: wanted, context: context, filtered: !!q || mineOnly };
  }
  function isFolded(c) { return folded ? folded.indexOf(c.id) >= 0 : c.kind === "main"; }
  function setFolded(c, on) {
    if (!folded) folded = cats.filter(function (k) { return k.kind === "main"; }).map(function (k) { return k.id; });
    folded = folded.filter(function (x) { return x !== c.id; });
    if (on) folded.push(c.id);
    store(FOLD_KEY, folded);
  }

  function jumpTo(start) {  // the passage in this transcript: in view and lit up a moment
    var span = box.querySelector('[data-s="' + start + '"]');
    if (!span) {
      var all = box.querySelectorAll("[data-s]");
      for (var i = 0; i < all.length; i++) if (Number(all[i].getAttribute("data-s")) > start) break;
      span = all[Math.max(0, i - 1)];
    }
    if (!span) return;
    span.scrollIntoView({ block: "center", behavior: "smooth" });
    span.classList.remove("tc-flash");
    void span.offsetWidth;
    span.classList.add("tc-flash");
  }

  function spotsOf(c, host) {
    var here = codings.filter(function (k) { return k.cat === c.id; });
    var listEl = document.createElement("div");
    listEl.className = "tc-side-spots small";
    listEl.style.setProperty("--tc", tint(c));
    here.forEach(function (k) {
      var a = document.createElement("a");
      a.href = "#";
      var w = document.createElement("span");
      w.className = "tc-side-where";
      w.textContent = de_en("dieses Interview: ", "this interview: ");
      a.appendChild(w);
      a.appendChild(document.createTextNode(de_en("„", "“") + (k.quote || "").slice(0, 120) + de_en("“", "”")));
      a.addEventListener("click", function (e) { e.preventDefault(); jumpTo(k.start); });
      listEl.appendChild(a);
    });
    var url = (aside && aside.getAttribute("data-spots-url") || "").replace(/\/0\/spots$/, "/" + c.id + "/spots");
    function others(d) {
      var rid = Number(root.getAttribute("data-rid"));
      var rest = (d.spots || []).filter(function (x) { return x.rid !== rid; });
      rest.forEach(function (x) {
        var a = document.createElement("a");
        a.href = x.url;
        var w = document.createElement("span");
        w.className = "tc-side-where";
        w.textContent = x.where + " ";
        a.appendChild(w);
        a.appendChild(document.createTextNode(de_en("„", "“") + x.quote.slice(0, 120) + de_en("“", "”")));
        listEl.appendChild(a);
      });
      if (!here.length && !rest.length) {
        var none = document.createElement("p");
        none.className = "muted";
        none.textContent = de_en("Noch keine Stellen.", "No passages yet.");
        listEl.appendChild(none);
      }
      if (d.total) {
        var all = document.createElement("a");
        all.href = d.all_url;
        all.className = "tc-side-where";
        all.textContent = de_en("Alle {n} Stellen ansehen", "View all {n} passages").replace("{n}", d.total);
        listEl.appendChild(all);
      }
    }
    if (url && spotCache[c.id]) others(spotCache[c.id]);
    else if (url) {
      fetch(url, { credentials: "same-origin", headers: { "X-Requested-With": "fetch" } })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (d) { if (d && d.ok) { spotCache[c.id] = d; others(d); } })
        .catch(function () { /* the passages of this interview stand already */ });
    }
    host.appendChild(listEl);
  }

  // "Taste": which key 1 to 9 assigns the category (one key per category; a key taken moves here)
  function keyChoice(c, host) {
    var url = root.getAttribute("data-keys-url");
    if (!url) return;
    var label = document.createElement("label");
    label.className = "tc-side-key small";
    label.appendChild(document.createTextNode(de_en("Taste", "Key") + " "));
    var sel = document.createElement("select");
    var none = document.createElement("option");
    none.value = "";
    none.textContent = de_en("keine", "none");
    sel.appendChild(none);
    for (var k = 1; k <= 9; k++) {
      var o = document.createElement("option");
      var other = catOf(keyMap[String(k)]);
      o.value = String(k);
      o.textContent = String(k) + (other && other.id !== c.id ? " (" + other.name + ")" : "");
      sel.appendChild(o);
    }
    sel.value = keyOf(c);
    sel.addEventListener("change", function () {
      var slot = sel.value || keyOf(c);
      if (!slot) return;
      post(url, { slot: slot, cat: sel.value ? c.id : "" }).then(function (d) {
        if (!d.ok) { say(d.error || de_en("Nicht gespeichert.", "Not saved.")); sel.value = keyOf(c); return; }
        keyMap = d.keys || {};
        drawSide();
        say(sel.value ? de_en("Taste {k}: ", "Key {k}: ").replace("{k}", sel.value) + c.name : de_en("Taste frei.", "Key free."));
      });
    });
    label.appendChild(sel);
    host.appendChild(label);
  }

  function drawSide() {
    side.textContent = "";
    if (sideOpen !== null && !catOf(sideOpen)) sideOpen = null;
    var q = search ? search.value.trim().toLowerCase() : "";
    var view = sideView(q, onlyMine);
    var hidden = {};  // below a folded category (a filter unfolds everything that holds a hit)
    var drawn = 0;
    cats.forEach(function (c) {
      var p = parentOf(c);
      if (p && (hidden[p.id] || (!view.filtered && isFolded(p)))) { hidden[c.id] = true; return; }
      if (view.filtered && !view.wanted[c.id] && !view.context[c.id]) return;
      drawn++;
      var li = document.createElement("li");
      li.className = "tc-side-" + c.kind + (view.context[c.id] ? " is-context" : "");
      li.style.setProperty("--tc", tint(c));
      if (c.level > 1) li.style.paddingLeft = (14 * (c.level - 1)) + "px";  // deeper levels further in
      var line = document.createElement("div");
      line.className = "tc-side-line";
      var kids = kidsOf(c);
      if (kids.length) {
        var fold = document.createElement("button");
        fold.type = "button";
        fold.className = "tc-side-fold";
        var open = view.filtered || !isFolded(c);
        fold.setAttribute("aria-expanded", open ? "true" : "false");
        fold.setAttribute("aria-label", (open ? de_en("Zuklappen: ", "Fold: ") : de_en("Aufklappen: ", "Unfold: ")) + c.name);
        fold.appendChild(icon("chevron-down", 14));
        fold.disabled = view.filtered;
        fold.addEventListener("click", function () {
          setFolded(c, !isFolded(c));
          drawSide();
          var again = side.querySelector('[data-tc-fold-cat="' + c.id + '"]');
          if (again) again.focus();
        });
        fold.setAttribute("data-tc-fold-cat", c.id);
        line.appendChild(fold);
      } else {
        var gap = document.createElement("span");
        gap.className = "tc-side-fold-none";
        line.appendChild(gap);
      }
      var row = document.createElement("button");
      row.type = "button";
      row.className = "tc-side-row";
      row.setAttribute("aria-expanded", sideOpen === c.id ? "true" : "false");
      row.setAttribute("data-tc-side-cat", c.id);
      var dot = document.createElement("span");
      dot.className = "tc-dot";
      dot.style.background = colour(c);
      row.appendChild(dot);
      if (c.num) {
        var num = document.createElement("span");
        num.className = "tc-side-num";
        num.textContent = c.num;
        row.appendChild(num);
      }
      var name = document.createElement("span");
      name.className = "tc-side-name";
      name.textContent = c.name + (c.kind === "candidate" ? " (" + de_en("Kandidat", "candidate") + ")" : "");
      row.appendChild(name);
      if (keyOf(c)) {
        var kk = document.createElement("kbd");
        kk.textContent = keyOf(c);
        kk.title = de_en("Taste {k}", "Key {k}").replace("{k}", keyOf(c));
        row.appendChild(kk);
      }
      var n = document.createElement("span");
      var sum = total(c);
      n.className = "tc-side-n" + (sum ? "" : " is-zero");
      n.textContent = sum;
      row.appendChild(n);
      line.appendChild(row);
      li.appendChild(line);
      if (sideOpen === c.id) {
        var text = document.createElement("div");
        text.className = "tc-about tc-side-about small";
        about(c, text);
        li.appendChild(text);
        keyChoice(c, li);
        spotsOf(c, li);
      }
      row.addEventListener("click", function () {
        sideOpen = sideOpen === c.id ? null : c.id;
        if (sideOpen !== null && kids.length && isFolded(c)) setFolded(c, false);  // its subcategories in view as well
        drawSide();
        var again = side.querySelector('[data-tc-side-cat="' + c.id + '"]');
        if (again) again.focus();
      });
      side.appendChild(li);
    });
    if (!drawn) {
      var none = document.createElement("li");
      none.className = "muted small";
      none.textContent = onlyMine && !q && !readonly ? de_en("Sie haben noch keine Kategorie angelegt.", "You have not created a category yet.")
        : de_en("Keine Kategorie gefunden.", "No category found.");
      side.appendChild(none);
    }
  }
  if (search) search.addEventListener("input", drawSide);
  if (aside) {
    aside.querySelectorAll("[data-tc-mine]").forEach(function (b) {
      b.setAttribute("aria-pressed", (b.getAttribute("data-tc-mine") === "1") === onlyMine ? "true" : "false");
      b.addEventListener("click", function () {
        onlyMine = b.getAttribute("data-tc-mine") === "1";
        store(MINE_KEY, onlyMine);
        aside.querySelectorAll("[data-tc-mine]").forEach(function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); });
        drawSide();
      });
    });
  }

  // --- marking -------------------------------------------------------------------------------------------------
  function offsetOf(node, off) {
    var el = node.nodeType === 3 ? node.parentNode : node;
    if (node.nodeType !== 3) {  // an element: the start of its child at `off`, or the end of the one before
      var child = node.childNodes[off];
      if (child && child.getAttribute && child.getAttribute("data-s") !== null) return Number(child.getAttribute("data-s"));
      var prev = node.childNodes[off - 1];
      if (prev && prev.getAttribute && prev.getAttribute("data-s") !== null) return Number(prev.getAttribute("data-s")) + prev.textContent.length;
      return null;
    }
    var s = el && el.getAttribute ? el.getAttribute("data-s") : null;
    return s === null ? null : Number(s) + off;
  }

  function marked() {
    var sel = window.getSelection();
    if (!sel || sel.isCollapsed || !sel.rangeCount) return null;
    var r = sel.getRangeAt(0);
    if (!box.contains(r.startContainer) || !box.contains(r.endContainer)) return null;
    var a = offsetOf(r.startContainer, r.startOffset), b = offsetOf(r.endContainer, r.endOffset);
    if (a === null || b === null || a === b) return null;
    var rect = r.getBoundingClientRect();
    if (!rect.height) {  // some browsers give an empty box for a range: the line it starts in instead
      var host = r.startContainer.nodeType === 3 ? r.startContainer.parentNode : r.startContainer;
      rect = host.getBoundingClientRect();
    }
    return { start: Math.min(a, b), end: Math.max(a, b), rect: rect };
  }

  // touch (Ralf 2026-10-28): the last pointer decides; a phone shows the list and the info box as a sheet from below
  var lastPointer = window.matchMedia && window.matchMedia("(pointer: coarse)").matches ? "touch" : "mouse";
  document.addEventListener("pointerdown", function (e) { lastPointer = e.pointerType || "mouse"; }, true);
  function touching() { return lastPointer !== "mouse"; }
  function narrow() { return !!(window.matchMedia && window.matchMedia("(max-width: 600px)").matches); }

  function placeBox(el, rect) {
    el.hidden = false;
    var sheet = narrow() && (el === pop || el === info);
    el.classList.toggle("is-sheet", sheet);
    if (sheet) {  // fixed at the bottom by its class; the marked passage stays visible above it
      el.style.top = el.style.left = "";
      var free = window.innerHeight - el.offsetHeight - 16;
      if (rect.bottom > free) window.scrollBy(0, rect.bottom - free);
      return;
    }
    var top = rect.bottom + 8, left = Math.max(8, Math.min(rect.left, window.innerWidth - el.offsetWidth - 8));
    if (top + el.offsetHeight > window.innerHeight - 8) top = Math.max(8, rect.top - el.offsetHeight - 8);
    el.style.top = top + "px";
    el.style.left = left + "px";
    keepInView(el);
  }

  // the box stays inside the window: after it grew (the form "Neue Kategorie" opened), after the window changed, and
  // while it is dragged by its handle (Ralf 2026-10-28: it stuck out at the bottom and could not be moved)
  function keepInView(el) {
    if (el.hidden || (el.tagName === "DIALOG" && !el.open) || el.classList.contains("is-sheet")) return;
    var r = el.getBoundingClientRect();
    var top = Math.min(r.top, window.innerHeight - 8 - r.height), left = Math.min(r.left, window.innerWidth - 8 - r.width);
    el.style.top = Math.max(8, top) + "px";
    el.style.left = Math.max(8, left) + "px";
  }
  window.addEventListener("resize", function () { keepInView(pop); keepInView(info); if (quickDialog.open && quickDialog.style.margin === "0px") keepInView(quickDialog); });
  [quickDialog].forEach(function (el) {
    var handle = el.querySelector("[data-tc-drag]");
    if (!handle) return;
    handle.addEventListener("pointerdown", function (e) {
      e.preventDefault();
      if (e.target.closest("button")) return;  // the close button stays a button
      var r = el.getBoundingClientRect(), dx = e.clientX - r.left, dy = e.clientY - r.top;
      el.style.margin = "0";  // a modal dialog is centred by its margins: from now on placed by left and top
      el.style.left = r.left + "px";
      el.style.top = r.top + "px";
      handle.setPointerCapture(e.pointerId);
      function move(ev) {
        el.style.left = ev.clientX - dx + "px";
        el.style.top = ev.clientY - dy + "px";
        keepInView(el);
      }
      function up() {
        handle.removeEventListener("pointermove", move);
        handle.removeEventListener("pointerup", up);
      }
      handle.addEventListener("pointermove", move);
      handle.addEventListener("pointerup", up);
    });
  });

  var boldButton = pop.querySelector("[data-tc-bold]");
  function openPop(m) {
    if (readonly) return;
    if (placing) { placeAgain(m); return; }  // "Neu zuordnen": the passage just marked is the new place
    selection = m;
    recoding = null;
    if (boldButton) boldButton.hidden = false;
    if (popTitle) popTitle.textContent = de_en("Kategorie zuordnen", "Assign category");
    info.hidden = true;
    filter.value = "";
    fill();
    placeBox(pop, m.rect);
    if (!touching()) filter.focus();  // on a phone or tablet the keyboard would cover the list
  }
  function closePop() { pop.hidden = true; selection = null; recoding = null; }

  // "Andere Kategorie …" in the box of a coded passage: the same list, a choice moves the passage (feedback 2026-11-06)
  function openRecode(c, rect) {
    selection = null;
    recoding = c;
    if (popTitle) popTitle.textContent = de_en("Andere Kategorie", "Other category");
    if (boldButton) boldButton.hidden = true;
    info.hidden = true;
    filter.value = "";
    fill();
    placeBox(pop, rect);
    if (!touching()) filter.focus();
  }

  // the categories of the list: the whole tree in its order, or what the filter finds by name, path or number
  function matches() {
    var q = filter.value.trim().toLowerCase();
    var from = recoding ? recoding.cat : null;  // moving a passage: not to the category it has
    return cats.filter(function (c) {
      if (c.id === from) return false;
      if (!q) return true;
      if (/^\d+(\.\d*)*$/.test(q)) return hit(c, q);
      return (c.name + " " + (c.parent || "")).toLowerCase().indexOf(q) >= 0;
    });
  }

  // the list: one entry is the active one (the first, or chosen by hovering, the arrow keys or the info button on a
  // touch screen); the preview below it shows what that category says. Enter takes the active one.
  var active = 0, shownCats = [];
  function setActive(i, scroll) {
    if (!shownCats.length) { preview.hidden = true; return; }
    active = Math.max(0, Math.min(i, shownCats.length - 1));
    list.querySelectorAll(".tc-pop-item[data-i]").forEach(function (b) {
      var on = Number(b.getAttribute("data-i")) === active;
      b.classList.toggle("is-active", on);
      b.setAttribute("aria-current", on ? "true" : "false");
      if (on && scroll && b.scrollIntoView) b.scrollIntoView({ block: "nearest" });
    });
    about(shownCats[active], preview);
    preview.hidden = false;
  }

  function fill() {
    list.textContent = "";
    var infoIcon = root.getAttribute("data-icon-info");
    var q = filter.value.trim();
    shownCats = matches();
    var keyed = Object.keys(keyMap).sort().map(function (k) { return catOf(keyMap[k]); })
      .filter(function (c) { return c && (!recoding || c.id !== recoding.cat); });
    if (!q && touching() && keyed.length) {  // no keys on a finger: the categories with one come first
      var row = document.createElement("li");
      row.className = "tc-pop-keys";
      keyed.forEach(function (c) {
        var kb = document.createElement("button");
        kb.type = "button";
        kb.className = "button button-small button-secondary";
        kb.style.setProperty("--tc", tint(c));
        kb.textContent = keyOf(c) + " " + c.name;
        kb.addEventListener("click", function () { assign(c.id); });
        row.appendChild(kb);
      });
      list.appendChild(row);
    }
    shownCats.forEach(function (c, i) {
      var li = document.createElement("li");
      li.className = c.kind === "main" ? "is-main" : "";
      li.style.setProperty("--tc", tint(c));
      if (!q && c.level > 1) li.style.paddingLeft = (14 * (c.level - 1)) + "px";
      var b = document.createElement("button");
      b.type = "button";
      b.className = "tc-pop-item";
      b.setAttribute("data-i", i);
      var dot = document.createElement("span");
      dot.className = "tc-dot";
      dot.style.background = colour(c);
      b.appendChild(dot);
      if (c.num) {
        var num = document.createElement("span");
        num.className = "tc-side-num";
        num.textContent = c.num;
        b.appendChild(num);
      }
      var t = document.createElement("span");
      t.className = "tc-pop-name";
      t.textContent = q && c.kind === "sub" ? label(c) : c.name;  // a hit of the filter shows where it hangs
      b.appendChild(t);
      var key = keyOf(c);
      if (!q && key) {
        var k = document.createElement("kbd");
        k.textContent = key;
        b.appendChild(k);
      }
      var sum = total(c);
      var cnt = document.createElement("span");
      cnt.className = "tc-side-n" + (sum ? "" : " is-zero");
      cnt.textContent = sum;
      b.appendChild(cnt);
      b.addEventListener("click", function () { assign(c.id); });
      b.addEventListener("mouseenter", function () { if (!touching()) setActive(i); });
      li.appendChild(b);
      // on a touch screen a tap assigns; this button only shows what the category says
      var more = document.createElement("button");
      more.type = "button";
      more.className = "icon-btn tc-pop-info";
      more.setAttribute("aria-label", de_en("Definition zeigen: ", "Show the definition: ") + c.name);
      if (infoIcon) {
        var svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        svg.setAttribute("class", "icon");
        svg.setAttribute("width", "18");
        svg.setAttribute("height", "18");
        svg.setAttribute("aria-hidden", "true");
        var use = document.createElementNS("http://www.w3.org/2000/svg", "use");
        use.setAttribute("href", infoIcon);
        svg.appendChild(use);
        more.appendChild(svg);
      } else {
        more.textContent = "i";
      }
      more.addEventListener("click", function () { setActive(i); if (preview.scrollIntoView) preview.scrollIntoView({ block: "nearest" }); });
      li.appendChild(more);
      list.appendChild(li);
    });
    setActive(0);
    if (recoding || /^\d+(\.\d*)*$/.test(q)) return;  // a number names no new category
    var li = document.createElement("li");
    li.className = "is-new";
    var nb = document.createElement("button");
    nb.type = "button";
    nb.className = "tc-pop-item tc-pop-new";
    nb.textContent = q ? de_en("+ Neue Kategorie „", "+ New category “") + q + de_en("“", "”") : de_en("+ Neue Kategorie", "+ New category");
    nb.addEventListener("click", function () { openQuick(q); });
    li.appendChild(nb);
    list.appendChild(li);
    setActive(0);
  }

  function assign(catId) {
    if (readonly) return;
    if (recoding) { var c = recoding; closePop(); recodeTo(c, catId); return; }
    if (!selection) return;
    var m = selection;
    closePop();
    post(root.getAttribute("data-add-url"), { start: m.start, end: m.end, cat: catId }).then(function (d) {
      if (!d.ok) {
        if (d.network) selection = m;  // the passage stays marked: choosing the category again tries once more
        say(d.error || de_en("Nicht gespeichert.", "Not saved."));
        return;
      }
      codings.push(d.coding);
      codings.sort(function (a, b) { return a.start - b.start || a.end - b.end; });
      var c = catOf(catId);
      if (c) c.n += 1;
      window.getSelection().removeAllRanges();
      draw();
      say(de_en("Zugeordnet: ", "Assigned: ") + (c ? c.name : ""));
    });
  }

  // "Fett" (or Ctrl+B) for the marked passage: stored by place and wording, the text itself stays as it is
  function bold() {
    if (!selection) return;
    var m = selection;
    closePop();
    post(base.replace(/\/codings$/, "/highlights"), { start: m.start, end: m.end }).then(function (d) {
      if (!d.ok) { say(d.error || de_en("Nicht gespeichert.", "Not saved.")); return; }
      marks.push(d.mark);
      window.getSelection().removeAllRanges();
      draw();
      say(de_en("Fett.", "Bold."));
    });
  }
  function unbold(id) {
    post(base.replace(/\/codings$/, "/highlights") + "/" + id + "/delete").then(function (d) {
      if (!d.ok) { say(d.error || de_en("Nicht gespeichert.", "Not saved.")); return; }
      marks = marks.filter(function (k) { return k.id !== id; });
      info.hidden = true;
      draw();
      say(de_en("Nicht mehr fett.", "No longer bold."));
    });
  }
  if (boldButton) boldButton.addEventListener("click", bold);

  // a coded passage to another category: place, author, memos stay; an anchor or example slot of the old one goes, so
  // the server asks first. "Rückgängig" in the status line takes it back.
  function moved(coding, from) {
    codings = codings.map(function (k) { return k.id === coding.id ? coding : k; });
    var a = catOf(from), b = catOf(coding.cat);
    if (a) a.n = Math.max(0, a.n - 1);
    if (b) b.n += 1;
    if (anchors[String(from)] === coding.id) delete anchors[String(from)];
    if (examples[String(from)]) examples[String(from)] = examples[String(from)].filter(function (x) { return x !== coding.id; });
    spotCache = {};
    draw();
  }
  function recodeTo(c, catId, sure) {
    post(base + "/" + c.id + "/recode", { cat: catId, sure: sure ? 1 : "" }).then(function (d) {
      if (d.ask) {
        window.askConfirm({ title: de_en("Stelle verschieben?", "Move the passage?"), note: d.ask, ok: de_en("Verschieben", "Move") })
          .then(function (yes) { if (yes) recodeTo(c, catId, true); });
        return;
      }
      if (!d.ok) { say(d.error || de_en("Nicht verschoben.", "Not moved.")); return; }
      var from = c.cat, to = catOf(d.coding.cat);
      moved(d.coding, from);
      undoOffer(de_en("Verschoben nach: ", "Moved to: ") + (to ? to.name : ""), function () {
        post(d.undo_url).then(function (u) {
          if (!u.ok) { say(u.error || de_en("Nicht zurückgenommen.", "Not undone.")); return; }
          moved(u.coding, d.coding.cat);
          say(de_en("Zurückgenommen.", "Taken back."));
        });
      });
    });
  }
  function undoOffer(message, run) {
    say(message);
    if (!status) return;
    var b = document.createElement("button");
    b.type = "button";
    b.className = "button button-small button-secondary tc-undo";
    b.textContent = de_en("Rückgängig", "Undo");
    b.addEventListener("click", function () { b.disabled = true; run(); });
    status.appendChild(document.createTextNode(" "));
    status.appendChild(b);
  }

  // dragging onto a category of the side (feedback 2026-11-06, P8/P9): a marked passage (mouse; the browser's own
  // dragging of a selection) is assigned, a coded passage (from its box) is moved. The category under the pointer is
  // outlined dashed; a folded one unfolds after a moment; Esc cancels (the browser ends the dragging).
  var dropOn = null, unfoldTimer = null;
  function dropTarget(el) {
    if (dropOn === el) return;
    if (dropOn) dropOn.classList.remove("is-drop");
    clearTimeout(unfoldTimer);
    dropOn = el;
    if (!el) return;
    el.classList.add("is-drop");
    var c = catOf(Number(el.getAttribute("data-tc-side-cat")));
    if (c && kidsOf(c).length && isFolded(c)) {
      unfoldTimer = setTimeout(function () {
        setFolded(c, false);
        drawSide();
        dropOn = null;
        dropTarget(side.querySelector('[data-tc-side-cat="' + c.id + '"]'));
      }, 700);
    }
  }
  function endDrag() {
    if (dragging && dragging.kind === "coding") info.hidden = true;
    dropTarget(null);
    dragging = null;
    if (aside) aside.classList.remove("is-dragging");
  }
  function startDrag(what, e) {
    dragging = what;
    if (aside) aside.classList.add("is-dragging");
    if (e.dataTransfer) {
      e.dataTransfer.effectAllowed = "copyMove";
      try { e.dataTransfer.setData("text/plain", what.kind === "mark" ? text.slice(what.m.start, what.m.end) : what.coding.quote || ""); } catch (x) { /* some browsers refuse */ }
    }
    say(de_en("Auf eine Kategorie im Kategoriensystem ziehen; Esc bricht ab.", "Drag onto a category of the category system; Esc cancels."));
  }
  box.addEventListener("dragstart", function (e) {
    if (touching() || readonly) return;
    var m = marked();
    if (!m) return;
    closePop();
    startDrag({ kind: "mark", m: m }, e);
  });
  side.addEventListener("dragover", function (e) {
    if (!dragging) return;
    var row = e.target.closest ? e.target.closest("[data-tc-side-cat]") : null;
    if (row && dragging.kind === "coding" && Number(row.getAttribute("data-tc-side-cat")) === dragging.coding.cat) row = null;
    dropTarget(row);
    if (!row) return;
    e.preventDefault();
    if (e.dataTransfer) e.dataTransfer.dropEffect = dragging.kind === "mark" ? "copy" : "move";
  });
  side.addEventListener("dragleave", function (e) {
    if (dropOn && !dropOn.contains(e.relatedTarget)) dropTarget(null);
  });
  side.addEventListener("drop", function (e) {
    var row = dropOn, what = dragging;
    endDrag();
    if (!row || !what) return;
    e.preventDefault();
    var id = Number(row.getAttribute("data-tc-side-cat"));
    if (what.kind === "mark") { selection = what.m; recoding = null; assign(id); }
    else recodeTo(what.coding, id);
  });
  document.addEventListener("dragend", function () { if (dragging) { endDrag(); say(""); } });

  // a new category on the spot: under a main category (a subcategory), or a main category / candidate
  function openQuick(name) {
    pending = selection;
    created = false;
    pop.hidden = true;  // the list closes; the passage stays marked for the dialog
    quickDialog.style.margin = "";
    quickDialog.style.left = quickDialog.style.top = "";
    if (quickDialog.showModal && !quickDialog.open) quickDialog.showModal();
    quick.elements.name.value = name || "";
    var sel = quick.querySelector("[data-tc-parents]");
    sel.textContent = "";
    cats.filter(function (c) { return c.kind !== "candidate" && c.deeper !== false; }).forEach(function (c) {
      var o = document.createElement("option");
      o.value = c.id;
      o.textContent = c.name;
      o.setAttribute("data-path", label(c));  // the whole path: a subcategory may stand under any level
      o.setAttribute("data-num", c.num || "");
      o.setAttribute("data-level", c.level || 1);
      o.setAttribute("data-n", total(c));
      if (c.kind === "main") o.setAttribute("data-main", "1");
      sel.appendChild(o);
    });
    var top = document.createElement("option");
    top.setAttribute("data-main", "1");
    top.value = "";
    top.textContent = root.getAttribute("data-may-main") ? de_en("— als Hauptkategorie —", "— as a main category —")
      : de_en("— als Kandidat für eine Hauptkategorie —", "— as a candidate for a main category —");
    sel.appendChild(top);
    if (window.tcPicker) window.tcPicker(sel);  // the tree with search and numbers (tc_picker.js)
    fillAfter();
    quick.querySelector("[data-tc-quick-error]").hidden = true;
    quick.elements.definition.focus();
  }

  // "Einordnen nach …": the categories directly under the chosen one (or the main categories), drawn anew when
  // "Unter" changes; at the end unless chosen otherwise
  function fillAfter() {
    var parent = quick.elements.parent.value;
    var rows = cats.filter(function (c) {
      if (parent) return c.kind === "sub" && String(c.parent_id) === parent;
      return c.kind === (root.getAttribute("data-may-main") ? "main" : "candidate");
    }).map(function (c) { return [c.id, c.name]; });
    if (window.tcAfterOptions) window.tcAfterOptions(quick.elements.after, rows, null);
  }
  quick.elements.parent.addEventListener("change", fillAfter);

  quick.addEventListener("submit", function (e) {
    e.preventDefault();
    var parent = quick.elements.parent.value;
    var body = { name: quick.elements.name.value, definition: quick.elements.definition.value,
                 kind: parent ? "sub" : "main", parent: parent, anyway: quick.getAttribute("data-anyway") || "",
                 after: quick.elements.after.value };
    post(root.getAttribute("data-quick-url"), body).then(function (d) {
      var err = quick.querySelector("[data-tc-quick-error]");
      if (!d.ok) {
        err.hidden = false;
        if (d.similar && d.similar.length) {
          err.textContent = d.error + " " + d.similar.map(function (s) { return s.name; }).join(", ") + ". " +
            de_en("Nochmals „Anlegen und zuordnen“ legt sie trotzdem an.", "“Create and assign” again creates it anyway.");
          quick.setAttribute("data-anyway", "1");
        } else {
          err.textContent = d.error || de_en("Nicht angelegt.", "Not created.");
        }
        return;
      }
      quick.removeAttribute("data-anyway");
      if (d.categories) cats = d.categories; else cats.push(d.category);  // in their order, the new one where it was put
      editable[String(d.category.id)] = true;
      created = true;
      selection = pending;
      quickDialog.close();
      assign(d.category.id);
    });
  });
  quickDialog.querySelectorAll("[data-tc-quick-cancel]").forEach(function (b) {
    b.addEventListener("click", function () { quickDialog.close(); });
  });
  // Esc or "Abbrechen": back to the list of the marked passage
  quickDialog.addEventListener("close", function () {
    if (!created && pending) openPop(pending);
    pending = null;
  });

  filter.addEventListener("input", fill);
  filter.addEventListener("keydown", function (e) {
    if (e.key === "Escape") { closePop(); return; }
    if ((e.ctrlKey || e.metaKey) && (e.key === "b" || e.key === "B") && selection && !recoding) { e.preventDefault(); bold(); return; }
    if (e.key === "Enter") {
      e.preventDefault();
      var chosen = shownCats[active] || matches()[0];
      if (chosen) assign(chosen.id);
      return;
    }
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      setActive(active + (e.key === "ArrowDown" ? 1 : -1), true);
      return;
    }
    // a digit in the empty field: the person's key for a category, unless a "." or another digit follows at once,
    // which searches the number ("3.1"; feedback 2026-11-06)
    if (keyWait && e.key !== "." && !/^[0-9]$/.test(e.key)) { clearTimeout(keyWait.timer); keyWait = null; }
    if (keyWait && (e.key === "." || /^[0-9]$/.test(e.key))) {
      clearTimeout(keyWait.timer);
      e.preventDefault();
      filter.value = keyWait.digit + e.key;
      keyWait = null;
      fill();
      return;
    }
    if (/^[1-9]$/.test(e.key) && !filter.value) {
      var id = keyMap[e.key];
      if (id && catOf(id)) {
        e.preventDefault();
        var digit = e.key;
        keyWait = { digit: digit, timer: setTimeout(function () { keyWait = null; assign(id); }, 450) };
      }
    }
  });
  var keyWait = null;

  box.addEventListener("mouseup", function () {
    if (touching()) return;  // a tap's mouseup: the selection below decides
    setTimeout(function () { var m = marked(); if (m) openPop(m); }, 0);
  });
  // marking by touch (long press, then the handles): the list opens once the selection rests a moment, and follows
  // the handles while it is open
  var resting = null, shown = "";
  document.addEventListener("selectionchange", function () {
    if (!touching()) return;
    clearTimeout(resting);
    resting = setTimeout(function () {
      var m = marked();
      if (!m) return;
      var key = m.start + ":" + m.end;
      if (!pop.hidden && key === shown) return;
      shown = key;
      openPop(m);
    }, 450);
  });
  document.addEventListener("keyup", function (e) {
    if (e.shiftKey && pop.hidden) { var m = marked(); if (m) openPop(m); }  // marked with the keyboard
  });
  document.addEventListener("mousedown", function (e) {
    if (!pop.hidden && !pop.contains(e.target)) closePop();
    if (!info.hidden && !info.contains(e.target) && !e.target.closest(".tc-hl, .tc-bold")) info.hidden = true;
  });

  // --- a coded passage: its categories, removing, the anchor example ----------------------------------------------
  function showInfo(span) {
    var ids = (span.getAttribute("data-codings") || "").split(" ");
    var mids = (span.getAttribute("data-marks") || "").split(" ");
    var sids = (span.getAttribute("data-sugg") || "").split(" ");
    info.textContent = "";
    sugg.filter(function (c) { return sids.indexOf(c.id) >= 0; }).forEach(function (c) {
      var cat = catOf(c.cat), row = document.createElement("div");
      row.className = "tc-info-row tc-info-sug";
      var head = document.createElement("p");
      head.className = "small";
      var strong = document.createElement("strong");
      strong.textContent = de_en("KI-Vorschlag: ", "AI suggestion: ") + (cat ? label(cat) : "");
      head.appendChild(strong);
      row.appendChild(head);
      if (c.reason) { var why = document.createElement("p"); why.className = "small muted"; why.textContent = c.reason; row.appendChild(why); }
      var actions = document.createElement("div");
      actions.className = "tc-info-actions";
      [["accept", de_en("Übernehmen", "Accept"), { ids: [c.id] }], ["discard", de_en("Verwerfen", "Discard"), { ids: [c.id] }],
       ["accept", de_en("Alle dieser Kategorie übernehmen", "Accept all of this category"), { cat: c.cat }],
       ["discard", de_en("Alle dieser Kategorie verwerfen", "Discard all of this category"), { cat: c.cat }]].forEach(function (a, i) {
        var b = document.createElement("button");
        b.type = "button";
        b.className = "button button-small " + (i === 0 ? "button-ai" : "button-secondary");
        b.textContent = a[1];
        b.addEventListener("click", function () { suggestionAction(a[0], a[2]); });
        actions.appendChild(b);
      });
      row.appendChild(actions);
      info.appendChild(row);
    });
    var mineShown = false;
    if (sizing && ids.indexOf(sizing.c.id) < 0) stopSizing();
    codings.filter(function (c) { return ids.indexOf(c.id) >= 0; }).forEach(function (c) {
      var cat = catOf(c.cat), row = document.createElement("div");
      row.className = "tc-info-row";
      var head = document.createElement("p");
      head.className = "small";
      var strong = document.createElement("strong");
      strong.textContent = cat ? label(cat) : "";
      head.appendChild(strong);
      head.appendChild(document.createTextNode(" · " + (c.origin === "ai" ? de_en("KI-Vorschlag, übernommen von ", "AI suggestion, accepted by ") + (c.accepted_by || c.by_name || "") : (c.by_name || ""))));
      if (anchors[String(c.cat)] === c.id) head.appendChild(document.createTextNode(" · " + de_en("Ankerbeispiel", "anchor example")));
      if (c.adjusted) head.appendChild(document.createTextNode(" · " + de_en("angepasst nach Korrektur", "adjusted after a correction")));
      row.appendChild(head);
      var q = document.createElement("p");
      q.className = "small muted";
      q.textContent = "„" + c.quote + "“";
      if (c.mine && !touching()) {  // to be dragged onto a category of the side, as "Andere Kategorie …"
        q.className += " tc-drag-quote";
        q.draggable = true;
        q.title = de_en("Auf eine Kategorie rechts ziehen, um die Stelle zu verschieben", "Drag onto a category on the right to move the passage");
        q.addEventListener("dragstart", function (e) {
          startDrag({ kind: "coding", coding: c }, e);  // the box closes when the dragging ends (endDrag)
        });
      }
      row.appendChild(q);
      var actions = document.createElement("div");
      actions.className = "tc-info-actions";
      if (editable[String(c.cat)] && anchors[String(c.cat)] !== c.id) {
        var a = document.createElement("button");
        a.type = "button";
        a.className = "button button-small button-secondary";
        a.textContent = de_en("Als Ankerbeispiel", "As anchor example");
        a.addEventListener("click", function () {
          post(base + "/" + c.id + "/anchor").then(function (d) {
            if (d.ok) { anchors[String(c.cat)] = c.id; info.hidden = true; say(de_en("Ankerbeispiel gesetzt.", "Anchor example set.")); }
            else say(d.error || "");
          });
        });
        actions.appendChild(a);
      }
      // memos at this passage (app/transcript_coding/memos.py): the dialog of transcript_coding_memos.js
      var memoEl = document.getElementById("tc-memos"), memoN = 0;
      if (memoEl) JSON.parse(memoEl.textContent || "[]").forEach(function (m) { if (m.kind === "passage" && m.coding === c.id) memoN++; });
      var mb = document.createElement("button");
      mb.type = "button";
      mb.className = "button button-small button-secondary";
      mb.textContent = de_en("Memo", "Memo") + (memoN ? " (" + memoN + ")" : "");
      mb.setAttribute("data-memo-open", "");
      mb.setAttribute("data-kind", "passage");
      mb.setAttribute("data-rid", root.getAttribute("data-rid") || "");
      mb.setAttribute("data-coding", c.id);
      mb.setAttribute("data-title", "„" + (c.quote.length > 60 ? c.quote.slice(0, 60) + "…" : c.quote) + "“");
      mb.addEventListener("click", function () { info.hidden = true; });
      actions.appendChild(mb);
      // up to two further examples of the category (app/transcript_coding/view.py, toggle_example)
      if (editable[String(c.cat)] && anchors[String(c.cat)] !== c.id) {
        var isEx = (examples[String(c.cat)] || []).indexOf(c.id) >= 0;
        var ex = document.createElement("button");
        ex.type = "button";
        ex.className = "button button-small button-secondary";
        ex.textContent = isEx ? de_en("Kein Beispiel mehr", "No longer an example") : de_en("Als weiteres Beispiel", "As further example");
        ex.addEventListener("click", function () {
          post(base + "/" + c.id + "/example").then(function (d) {
            if (!d.ok) { say(d.error || ""); return; }
            var list = (examples[String(c.cat)] || []).filter(function (x) { return x !== c.id; });
            if (d.chosen) list.push(c.id);
            examples[String(c.cat)] = list;
            info.hidden = true;
            say(d.chosen ? de_en("Als weiteres Beispiel gewählt.", "Chosen as further example.") : de_en("Kein weiteres Beispiel mehr.", "No longer a further example."));
          });
        });
        actions.appendChild(ex);
      }
      if (c.mine && !readonly) {
        if (!mineShown) startSizing(c);  // the grips of the first own passage here; "Grenzen zeigen" for another
        else {
          var gb = document.createElement("button");
          gb.type = "button";
          gb.className = "button button-small button-secondary";
          gb.textContent = de_en("Grenzen zeigen", "Show limits");
          gb.addEventListener("click", function () { info.hidden = true; startSizing(c); });
          actions.appendChild(gb);
        }
        mineShown = true;
      }
      if (c.mine) {
        var mv = document.createElement("button");
        mv.type = "button";
        mv.className = "button button-small button-secondary";
        mv.textContent = de_en("Andere Kategorie …", "Other category …");
        mv.addEventListener("click", function () { openRecode(c, span.getBoundingClientRect()); });
        actions.appendChild(mv);
        var r = document.createElement("button");
        r.type = "button";
        r.className = "button button-small button-secondary";
        r.textContent = de_en("Entfernen", "Remove");
        r.addEventListener("click", function () { removeCoding(c.id); });
        actions.appendChild(r);
      }
      row.appendChild(actions);
      info.appendChild(row);
    });
    marks.filter(function (k) { return mids.indexOf(k.id) >= 0; }).forEach(function (k) {
      var row = document.createElement("div");
      row.className = "tc-info-row";
      var head = document.createElement("p");
      head.className = "small";
      var strong = document.createElement("strong");
      strong.textContent = de_en("Fett", "Bold");
      head.appendChild(strong);
      if (k.by_name) head.appendChild(document.createTextNode(" · " + k.by_name));
      row.appendChild(head);
      if (k.mine) {
        var actions = document.createElement("div");
        actions.className = "tc-info-actions";
        var b = document.createElement("button");
        b.type = "button";
        b.className = "button button-small button-secondary";
        b.textContent = de_en("Nicht mehr fett", "No longer bold");
        b.addEventListener("click", function () { unbold(k.id); });
        actions.appendChild(b);
        row.appendChild(actions);
      }
      info.appendChild(row);
    });
    placeBox(info, span.getBoundingClientRect());
  }

  function removeCoding(id) {
    post(base + "/" + id + "/delete").then(function (d) {
      if (!d.ok) { say(d.network ? d.error : de_en("Nicht entfernt.", "Not removed.")); return; }
      var gone = codings.filter(function (c) { return c.id === id; })[0];
      codings = codings.filter(function (c) { return c.id !== id; });
      if (gone) { var k = catOf(gone.cat); if (k) k.n = Math.max(0, k.n - 1); if (anchors[String(gone.cat)] === id) delete anchors[String(gone.cat)]; }
      info.hidden = true;
      draw();
      say(de_en("Entfernt.", "Removed."));
    });
  }

  // --- AI suggestions: ask section by section, accept, discard, take back -----------------------------------------
  var suggUrl = root.getAttribute("data-sugg-url") || "";
  function offerUndo(ids, message) {
    undoOffer(message, function () {
      post(suggUrl.replace("ACTION", "undo"), { ids: ids }).then(function (d) {
        if (d.ok) location.reload(); else say(d.error || de_en("Nicht zurückgenommen.", "Not undone."));
      });
    });
  }
  function suggestionAction(action, body) {
    var chosen = sugg.filter(function (c) { return body.ids ? body.ids.indexOf(c.id) >= 0 : c.cat === body.cat; });
    post(suggUrl.replace("ACTION", action), body).then(function (d) {
      if (!d.ok) { say(d.network ? d.error : de_en("Nicht gespeichert.", "Not saved.")); return; }
      var ids = chosen.map(function (c) { return c.id; });
      sugg = sugg.filter(function (c) { return ids.indexOf(c.id) < 0; });
      if (action === "accept") {
        (d.codings || []).forEach(function (c) { codings.push(c); var k = catOf(c.cat); if (k) k.n += 1; });
        codings.sort(function (a, b) { return a.start - b.start || a.end - b.end; });
      }
      info.hidden = true;
      draw();
      offerUndo(ids, action === "accept" ? de_en("Übernommen: ", "Accepted: ") + ids.length : de_en("Verworfen: ", "Discarded: ") + ids.length);
    });
  }
  var suggestButton = document.querySelector("[data-tc-suggest]");
  if (suggestButton) {
    suggestButton.addEventListener("click", function () {
      var total = Number(suggestButton.getAttribute("data-sections")) || 1, found = 0;
      suggestButton.disabled = true;
      function next(i) {
        if (i >= total) {
          suggestButton.disabled = false;
          say(de_en("Fertig: ", "Done: ") + found + de_en(" Vorschläge. Gestrichelte Stellen anklicken, um sie zu übernehmen oder zu verwerfen.", " suggestions. Click a dashed passage to accept or discard it."));
          return;
        }
        say(de_en("KI liest Abschnitt ", "AI reads section ") + (i + 1) + de_en(" von ", " of ") + total + " …");
        post(suggestButton.getAttribute("data-url"), { section: i }).then(function (d) {
          if (!d.ok) { suggestButton.disabled = false; say(d.error || de_en("Die KI hat nicht geantwortet.", "The AI did not answer.")); return; }
          sugg = sugg.concat(d.suggestions || []);
          found += (d.suggestions || []).length;
          draw();
          next(i + 1);
        });
      }
      next(0);
    });
  }

  // --- the limits of a coded passage (Drag-and-drop concept, E4) --------------------------------------------------
  // A click on an own passage (the team: every one) shows a grip at its start and at its end. Dragging one moves that
  // limit, snapped to whole words, and saves when let go; Shift+arrow moves the end by a word, Shift+Alt+arrow the
  // start (saved a moment after the last key). "Rückgängig" in the status line takes it back. Reading members see no
  // grips (app/transcript_coding/bounds.py).
  var sizing = null;  // {c: the coding, from: [start, end] as saved, grab: "start"/"end" while dragging, timer}
  var WORD = /[\p{L}\p{N}\-'’_]/u;
  function isWord(ch) { return !!ch && WORD.test(ch); }
  function wordStart(o) { while (o > 0 && isWord(text[o - 1]) && isWord(text[o])) o--; return o; }
  function wordEnd(o) { while (o < text.length && isWord(text[o]) && isWord(text[o - 1])) o++; return o; }
  function step(which, dir) {
    var c = sizing.c, o;
    if (which === "end" && dir > 0) {
      o = c.end;
      while (o < text.length && !isWord(text[o])) o++;
      while (o < text.length && isWord(text[o])) o++;
      return o;
    }
    if (which === "end") {
      o = c.end;
      while (o > c.start && isWord(text[o - 1])) o--;
      while (o > c.start && !isWord(text[o - 1])) o--;
      return o > c.start ? o : c.end;
    }
    if (dir > 0) {
      o = c.start;
      while (o < c.end && isWord(text[o])) o++;
      while (o < c.end && !isWord(text[o])) o++;
      return o < c.end ? o : c.start;
    }
    o = c.start;
    while (o > 0 && !isWord(text[o - 1])) o--;
    while (o > 0 && isWord(text[o - 1])) o--;
    return o;
  }
  function spanAt(pos, after) {  // the piece of text that starts (after: ends) at `pos`
    var spans = box.querySelectorAll("[data-s]");
    for (var i = 0; i < spans.length; i++) {
      var s = Number(spans[i].getAttribute("data-s"));
      if (after ? s + spans[i].textContent.length === pos : s === pos) return spans[i];
    }
    return null;
  }
  function drawGrips() {
    box.querySelectorAll(".tc-grip").forEach(function (g) { g.remove(); });
    if (!sizing) return;
    var now = codings.filter(function (k) { return k.id === sizing.c.id; })[0];
    if (!now) { sizing = null; return; }  // removed meanwhile
    if (now !== sizing.c) { sizing.c = now; sizing.from = [now.start, now.end]; }  // drawn anew from the server
    [["start", sizing.c.start, false], ["end", sizing.c.end, true]].forEach(function (g) {
      var at = spanAt(g[1], g[2]);
      if (!at) return;
      var grip = document.createElement("span");
      grip.className = "tc-grip tc-grip-" + g[0];
      grip.setAttribute("data-tc-grip", g[0]);
      grip.setAttribute("role", "button");
      grip.tabIndex = 0;
      grip.setAttribute("aria-label", g[0] === "start"
        ? de_en("Anfang der Stelle: ziehen oder Umschalt+Alt+Pfeil", "Start of the passage: drag or Shift+Alt+arrow")
        : de_en("Ende der Stelle: ziehen oder Umschalt+Pfeil", "End of the passage: drag or Shift+arrow"));
      grip.title = grip.getAttribute("aria-label");
      at.parentNode.insertBefore(grip, g[2] ? at.nextSibling : at);
    });
  }
  function startSizing(c) {
    if (sizing && sizing.c.id !== c.id) saveSize();
    if (!sizing || sizing.c.id !== c.id) sizing = { c: c, from: [c.start, c.end] };
    drawGrips();
  }
  function stopSizing() {
    if (!sizing) return;
    saveSize();
    sizing = null;
    drawGrips();
  }
  function setCoding(coding) {
    codings = codings.map(function (k) { return k.id === coding.id ? coding : k; });
    codings.sort(function (a, b) { return a.start - b.start || a.end - b.end; });
    if (sizing && sizing.c.id === coding.id) { sizing.c = coding; sizing.from = [coding.start, coding.end]; }
    spotCache = {};
    draw();
    drawGrips();
  }
  function moveLimit(which, pos) {  // the preview: the passage drawn with its new limit, not saved yet
    var c = sizing.c;
    if (which === "start") pos = Math.min(wordStart(pos), c.end - 1);
    else pos = Math.max(wordEnd(pos), c.start + 1);
    if (pos === c[which] || !text.slice(which === "start" ? pos : c.start, which === "start" ? c.end : pos).trim()) return false;
    c[which] = pos;
    draw();
    drawGrips();
    return true;
  }
  function saveSize() {
    var s = sizing;
    if (!s) return;
    clearTimeout(s.timer);
    if (s.c.start === s.from[0] && s.c.end === s.from[1]) return;
    var c = s.c, from = s.from.slice();
    s.from = [c.start, c.end];
    post(base + "/" + c.id + "/bounds", { start: c.start, end: c.end }).then(function (d) {
      if (!d.ok) {
        c.start = from[0]; c.end = from[1];
        if (sizing && sizing.c === c) sizing.from = from;
        draw();
        drawGrips();
        say(d.error || de_en("Nicht gespeichert.", "Not saved."));
        return;
      }
      setCoding(d.coding);
      undoOffer(de_en("Grenzen geändert: „", "Limits changed: “") + (d.coding.quote.length > 60 ? d.coding.quote.slice(0, 60) + "…" : d.coding.quote) + de_en("“", "”"), function () {
        post(d.undo_url).then(function (u) {
          if (!u.ok) { say(u.error || de_en("Nicht zurückgenommen.", "Not undone.")); return; }
          setCoding(u.coding);
          say(de_en("Zurückgenommen.", "Taken back."));
        });
      });
    });
  }
  function offsetAt(x, y) {
    var node, off;
    if (document.caretPositionFromPoint) {
      var p = document.caretPositionFromPoint(x, y);
      if (!p) return null;
      node = p.offsetNode; off = p.offset;
    } else if (document.caretRangeFromPoint) {
      var r = document.caretRangeFromPoint(x, y);
      if (!r) return null;
      node = r.startContainer; off = r.startOffset;
    } else return null;
    return node && box.contains(node) ? offsetOf(node, off) : null;
  }
  box.addEventListener("pointerdown", function (e) {
    var grip = e.target.closest && e.target.closest("[data-tc-grip]");
    if (!grip || !sizing) return;
    e.preventDefault();
    sizing.grab = grip.getAttribute("data-tc-grip");
    info.hidden = true;
    document.body.classList.add("tc-sizing");
    function move(ev) {
      var o = offsetAt(ev.clientX, ev.clientY);
      if (o !== null && sizing) moveLimit(sizing.grab, o);
    }
    function up() {
      document.removeEventListener("pointermove", move);
      document.removeEventListener("pointerup", up);
      document.removeEventListener("pointercancel", up);
      document.body.classList.remove("tc-sizing");
      if (!sizing) return;
      sizing.grab = null;
      saveSize();
    }
    document.addEventListener("pointermove", move);
    document.addEventListener("pointerup", up);
    document.addEventListener("pointercancel", up);
  });
  box.addEventListener("keydown", function (e) {
    if (!sizing || !e.shiftKey || (e.key !== "ArrowLeft" && e.key !== "ArrowRight")) return;
    var on = e.target.closest && (e.target.closest("[data-tc-grip]") || e.target.closest("[data-codings]"));
    if (!on || (on.hasAttribute("data-codings") && on.getAttribute("data-codings").split(" ").indexOf(sizing.c.id) < 0)) return;
    e.preventDefault();
    var which = e.altKey ? "start" : "end", pos = step(which, e.key === "ArrowRight" ? 1 : -1);
    if (pos !== sizing.c[which]) {
      sizing.c[which] = pos;
      draw();
      drawGrips();
    }
    info.hidden = true;
    var grip = box.querySelector('[data-tc-grip="' + which + '"]');
    if (grip) grip.focus();
    clearTimeout(sizing.timer);
    sizing.timer = setTimeout(saveSize, 700);
  });
  document.addEventListener("mousedown", function (e) {
    if (!sizing || e.target.closest("[data-tc-grip]") || info.contains(e.target)) return;
    var span = e.target.closest("[data-codings]");
    if (!span || span.getAttribute("data-codings").split(" ").indexOf(sizing.c.id) < 0) stopSizing();
  });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && sizing) stopSizing(); });

  box.addEventListener("click", function (e) {
    var span = e.target.closest(".tc-hl, .tc-bold");
    if (!span || !window.getSelection().isCollapsed) return;
    showInfo(span);
  });
  box.addEventListener("keydown", function (e) {
    var span = e.target.closest && e.target.closest(".tc-hl, .tc-bold");
    if (span && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); showInfo(span); }
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") { if (!info.hidden) info.hidden = true; }
  });
  // "Neu zuordnen" (list "Nicht mehr zuzuordnen"): mark the new place of the passage; its category, author, memos
  // and anchor stay (app/transcript_coding/correction.py). Esc or the button again cancels.
  var placing = null;
  function stopPlacing() {
    if (!placing) return;
    placing.button.setAttribute("aria-pressed", "false");
    placing = null;
  }
  function placeAgain(m) {
    var p = placing;
    stopPlacing();
    post(base + "/" + p.id + "/place", { start: m.start, end: m.end }).then(function (d) {
      if (!d.ok) { say(d.error || de_en("Nicht gespeichert.", "Not saved.")); return; }
      window.getSelection().removeAllRanges();
      codings = codings.filter(function (c) { return c.id !== d.coding.id; }).concat([d.coding]);
      codings.sort(function (a, b) { return a.start - b.start || a.end - b.end; });
      var item = p.button.closest("li"), list = item && item.parentNode;
      if (item) item.remove();
      if (list && !list.children.length) { var lostBox = list.closest(".tc-lost"); if (lostBox) lostBox.remove(); }
      var k = catOf(d.coding.cat);  // its count stays: it counted already while it could not be placed
      draw();
      say(de_en("Neu zugeordnet: ", "Placed anew: ") + (k ? k.name : ""));
    });
  }
  document.querySelectorAll("[data-tc-reassign]").forEach(function (b) {
    b.addEventListener("click", function () {
      if (placing && placing.button === b) { stopPlacing(); say(""); return; }
      stopPlacing();
      placing = { id: b.getAttribute("data-tc-reassign"), button: b };
      b.setAttribute("aria-pressed", "true");
      closePop();
      say(de_en("Jetzt die neue Stelle im Transkript markieren (Esc bricht ab).", "Now mark the new place in the transcript (Esc cancels)."));
      box.scrollIntoView({ block: "start" });
    });
  });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && placing) { stopPlacing(); say(""); } });
  document.querySelectorAll("[data-tc-remove]").forEach(function (b) {
    b.addEventListener("click", function () {
      post(base + "/" + b.getAttribute("data-tc-remove") + "/delete").then(function (d) { if (d.ok) b.closest("li").remove(); });
    });
  });

  draw();

  // the page brings itself up to date (transcript_coding_live.js): the new state of the interview and the categories,
  // drawn in place; not while a list, a dialog or the box of a passage is open (then false: asked again later)
  window.tcCodeRefresh = function (fresh) {
    if (!pop.hidden || !info.hidden || quickDialog.open || selection || pending || dragging || sizing) return false;
    data = fresh;
    text = fresh.text;
    codings = fresh.codings || [];
    cats = fresh.categories || [];
    sugg = fresh.suggestions || [];
    anchors = fresh.anchors || {};
    editable = fresh.editable || {};
    examples = fresh.examples || {};
    keyMap = fresh.keys || {};
    marks = fresh.marks || [];
    spotCache = {};
    draw();
    return true;
  };

  // a hit of the search (app/transcript_coding/search.py) opened with ?at=start-end: marked, in view, categories open
  (function () {
    var at = /[?&]at=(\d+)-(\d+)/.exec(location.search);
    if (!at) return;
    var a = Number(at[1]), b = Number(at[2]);
    function point(off) {
      var spans = box.querySelectorAll("[data-s]");
      for (var i = 0; i < spans.length; i++) {
        var s = Number(spans[i].getAttribute("data-s")), node = spans[i].firstChild;
        if (node && off >= s && off <= s + node.length) return [node, off - s];
      }
      return null;
    }
    var p = point(a), q = point(b);
    if (!p || !q) return;
    var range = document.createRange();
    range.setStart(p[0], p[1]);
    range.setEnd(q[0], q[1]);
    var sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);
    p[0].parentNode.scrollIntoView({ block: "center" });
    var m = marked();
    if (m) openPop(m);
  })();
})();
