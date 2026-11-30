// Page "Erscheinungsbild": the sample page in the frame and the contrast list follow the form while it is
// changed (the server derives the tones and checks the contrast); the form saves by itself in a draft, in the
// field with "Speichern".
(function () {
  var page = document.querySelector("[data-design]");
  if (!page) return;
  var form = page.querySelector("[data-design-form]"), frame = page.querySelector("[data-design-frame]");
  var list = page.querySelector("[data-design-checks]"), nameEl = page.querySelector("[data-design-name]");
  var LIGHT = ["accent", "background", "text", "surface"];
  var DARK = LIGHT.map(function (key) { return "dark_" + key; }), KEYS = LIGHT.concat(DARK);
  var HEX = /^#[0-9a-f]{6}$/i, timer = null, seq = 0, show = "";
  var presetField = form.querySelector("[data-preset-field]"), fixedNote = form.querySelector("[data-fixed-note]");
  var darkBox = form.querySelector("[data-design-dark]"), showBtn = page.querySelector("[data-design-show]");
  function field(key) { return form.querySelector('[data-colour="' + key + '"]'); }
  function pick(key) { return form.querySelector('[data-colour-pick="' + key + '"]'); }
  function value(key) { return field(key).value.trim().toLowerCase(); }
  function auto() { return form.elements.scheme && form.elements.scheme.value === "auto"; }
  function query() {
    var q = new URLSearchParams();
    LIGHT.forEach(function (key) { q.set(key, value(key)); });
    if (auto()) { q.set("scheme", "auto"); DARK.forEach(function (key) { q.set(key, value(key)); }); }
    ["preset", "font", "font_scale", "radius", "maps", "logo_position", "logo_size"].forEach(function (name) {
      if (form.elements[name]) q.set(name, form.elements[name].value);  // the logo fields exist only with a logo
    });
    return q;
  }
  function valid() { return (auto() ? KEYS : LIGHT).every(function (key) { return HEX.test(value(key)); }); }
  // A template of an institution is chosen by its button (its colours typed in are an own design); the open
  // templates are recognised by their colours.
  function markPreset() {
    var chosen = null;
    page.querySelectorAll("[data-preset]").forEach(function (btn) {
      var same = LIGHT.every(function (key) { return btn.dataset[key] === value(key); });
      var on = same && (!btn.dataset.font || presetField.value === btn.dataset.preset);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
      if (on) chosen = btn;
    });
    presetField.value = chosen ? chosen.dataset.preset : "custom";
    var fixed = !!(chosen && chosen.dataset.font);
    if (fixedNote) fixedNote.hidden = !fixed;
    form.querySelectorAll("[data-fixable]").forEach(function (el) {
      // really disabled, so nobody chooses a font that is not taken; the server sets the fixed parts anyway
      el.disabled = fixed;
      if (fixed && el.name === "font") el.value = chosen.dataset.font;
      if (fixed && el.name === "radius") el.value = chosen.dataset.radius;
      if (fixed && el.name === "logo_position") el.value = chosen.dataset.logoPosition || "right";
    });
  }
  function setColour(key, colour) {
    field(key).value = colour;
    if (HEX.test(colour)) pick(key).value = colour.toLowerCase();
  }
  function changed() { form.dispatchEvent(new Event("input", { bubbles: true })); }  // "ungespeichert"
  function showChecks(data) {
    if (nameEl) nameEl.textContent = data.name;
    list.textContent = "";
    data.checks.forEach(function (c) {
      var li = document.createElement("li");
      li.className = c.ok ? "is-ok" : "is-" + c.severity;
      var sample = document.createElement("span");
      sample.className = "design-check-sample"; sample.setAttribute("aria-hidden", "true"); sample.textContent = "Aa";
      sample.style.color = c.fg; sample.style.background = c.bg;
      var label = document.createElement("span"); label.className = "design-check-label"; label.textContent = c.label;
      var ratio = document.createElement("span"); ratio.className = "design-check-ratio"; ratio.textContent = c.ratio + " : 1";
      var state = document.createElement("span"); state.className = "design-check-state";
      state.textContent = c.ok ? de_en("in Ordnung", "fine") : (c.severity === "error" ? de_en("zu schwach", "too weak") : de_en("schwach", "weak"));
      li.append(sample, label, ratio, state);
      var keys = Object.keys(c.fix || {});
      if (keys.length && !form.querySelector("fieldset[disabled]")) {
        var fix = document.createElement("button");
        fix.type = "button"; fix.className = "chip design-check-fix";
        var fixes = keys.map(function (k) { return c.fix[k]; }).join(", ");
        fix.textContent = de_en("Nächste lesbare Farbe übernehmen (" + fixes + ")", "Use the nearest readable colour (" + fixes + ")");
        fix.addEventListener("click", function () { keys.forEach(function (k) { setColour(k, c.fix[k]); }); changed(); refresh(); });
        li.append(fix);
      }
      list.append(li);
    });
  }
  function refresh() {
    markPreset();
    // the dark colours and the button that shows the dark side exist only for a light look that follows the device
    var light = HEX.test(value("background")) && parseInt(value("background").slice(1, 3), 16) * 0.2126
      + parseInt(value("background").slice(3, 5), 16) * 0.7152 + parseInt(value("background").slice(5, 7), 16) * 0.0722 > 110;
    if (darkBox) darkBox.hidden = !auto();
    if (showBtn) { showBtn.hidden = !(auto() && light); if (showBtn.hidden) { show = ""; showBtn.setAttribute("aria-pressed", "false"); } }
    if (!valid()) return;
    var q = query(), mine = ++seq, top = 0;
    try { top = frame.contentWindow.scrollY; } catch (e) { /* not loaded yet */ }
    frame.addEventListener("load", function () { try { frame.contentWindow.scrollTo(0, top); } catch (e) { /* gone */ } }, { once: true });
    var sample = new URLSearchParams(q);
    if (auto()) sample.set("show", show || "light");
    frame.src = page.dataset.sample + "?" + sample.toString();
    fetch(page.dataset.check + "?" + q.toString(), { headers: { Accept: "application/json" } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) { if (data && mine === seq) showChecks(data); })
      .catch(function () { /* the list keeps its last state; the pre-launch check looks again on the server */ });
  }
  function later() { clearTimeout(timer); timer = setTimeout(refresh, 250); }
  KEYS.forEach(function (key) {
    if (!field(key)) return;
    pick(key).addEventListener("input", function () { field(key).value = pick(key).value; later(); });
    field(key).addEventListener("input", function () { if (HEX.test(value(key))) pick(key).value = value(key); later(); });
  });
  form.querySelectorAll("[data-design-field]").forEach(function (el) { el.addEventListener("change", later); });
  page.querySelectorAll("[data-preset]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      LIGHT.forEach(function (key) { setColour(key, btn.dataset[key]); });
      // a template with a dark partner brings its dark colours along
      DARK.forEach(function (key) { if (btn.dataset[key] && field(key)) setColour(key, btn.dataset[key]); });
      presetField.value = btn.dataset.preset;
      // a template with a look of its own sets font, corners and text size too (still changeable)
      [["font", "lookFont"], ["radius", "lookRadius"], ["font_scale", "lookFontScale"]].forEach(function (pair) {
        var el = form.querySelector("[name=" + pair[0] + "]");
        if (el && !el.disabled && btn.dataset[pair[1]]) el.value = btn.dataset[pair[1]];
      });
      changed();
      refresh();
    });
  });
  page.querySelectorAll("[data-design-width]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      page.querySelectorAll("[data-design-width]").forEach(function (b) { b.setAttribute("aria-pressed", b === btn ? "true" : "false"); });
      frame.classList.toggle("is-phone", btn.dataset.designWidth !== "");
    });
  });
  // "Farben aus dem Logo": the main colours of the logo as buttons; one click takes a colour as the accent
  var logoBox = page.querySelector("[data-logo-colours]");
  if (logoBox) logoBox.querySelector("[data-logo-colours-load]").addEventListener("click", function () {
    var out = logoBox.querySelector("[data-logo-colours-list]");
    out.textContent = "…";
    fetch(logoBox.dataset.logoColours, { headers: { Accept: "application/json" } })
      .then(function (r) { return r.ok ? r.json() : { colours: [] }; })
      .then(function (data) {
        out.textContent = "";
        if (!data.colours.length) { out.textContent = de_en("Im Logo wurden keine Farben außer Weiß, Schwarz und Grau gefunden.", "No colours other than white, black and grey were found in the logo."); return; }
        data.colours.forEach(function (c) {
          var btn = document.createElement("button");
          btn.type = "button"; btn.className = "design-logo-swatch"; btn.style.background = c.colour;
          btn.title = de_en(c.colour + " als Akzent übernehmen (Kontrast auf Weiß " + c.on_white + " : 1)", "Use " + c.colour + " as the accent (contrast on white " + c.on_white + " : 1)");
          btn.setAttribute("aria-label", btn.title);
          btn.addEventListener("click", function () { setColour("accent", c.colour); changed(); refresh(); field("accent").focus(); });
          out.append(btn);
        });
        out.append(document.createTextNode(de_en("anklicken: als Akzent übernehmen", "click: use as the accent")));
      })
      .catch(function () { out.textContent = de_en("Die Farben konnten nicht gelesen werden.", "The colours could not be read."); });
  });
  if (showBtn) showBtn.addEventListener("click", function () {
    show = show === "dark" ? "" : "dark";
    showBtn.setAttribute("aria-pressed", show === "dark" ? "true" : "false");
    refresh();
  });
})();

// data-submit-on-change, data-select-all and data-print: participant.js (also loaded on these pages and on the
// participant pages, which have no app.js)
