// The study plan (surveys/_fields_plan.html on the page "Studienplan" and in the wizard; architecture review
// 2026-11-29, E9): hypotheses, the method finder and taking over the sample target of the power analysis. Loaded only
// by those pages after app.js, whose helpers it uses (de_en, esc). The code is moved unchanged from app.js.

// The study plan (templates/surveys/_fields_plan.html, UI/UX audit 2026-10-05). V1: the question chosen as what
// explains is greyed out among what is explained and the other way round; one question on both sides gets the
// message at the row. V6: the method finder answers as soon as the goal is picked, from the data on the page; an
// empty "Design" takes the suggestion, another one gets a button "übernehmen".
(function () {
  function vars(row) {
    var iv = row.querySelector('select[name="h_iv"]'), dv = row.querySelector('select[name="h_dv"]');
    if (!iv || !dv) return;
    // "Unterschied" and "Wirkung" compare groups: a scale or a number (data-metric) is no choice under "Gruppen" /
    // "Bedingung"; one chosen before stays, and the line under "Verfahren" warns (study_plan.group_mismatch, X3)
    var kind = row.querySelector('select[name="h_kind"]');
    var groups = !!kind && (kind.value === "difference" || kind.value === "causal");
    // a descriptive assumption names one variable: the hidden other one blocks nothing (study_plan.ONE_VARIABLE)
    var one = !!kind && kind.value === "descriptive";
    [[iv, dv], [dv, iv]].forEach(function (pair) {
      Array.prototype.forEach.call(pair[1].options, function (o) {
        var metric = groups && pair[1] === iv && o.hasAttribute("data-metric");
        o.disabled = (!one && !!o.value && o.value === pair[0].value && o.value !== pair[1].value) || (metric && o.value !== iv.value);
        if (o.hasAttribute("data-metric") && pair[1] === iv)
          o.title = groups ? de_en("eine Skala oder Zahl bildet keine Gruppen", "a scale or number forms no groups") : "";
      });
    });
    var same = !one && !!iv.value && iv.value === dv.value;
    var msg = row.querySelector("[data-plan-same]");
    if (msg) msg.hidden = !same;
    iv.classList.toggle("is-invalid", same);
    dv.classList.toggle("is-invalid", same);
  }
  document.addEventListener("change", function (e) {
    var sel = e.target.closest && e.target.closest("select[data-plan-var]");
    if (sel && sel.closest(".plan-hyp")) vars(sel.closest(".plan-hyp"));
    // the kind "Vermittlung" shows the field for the mediator
    var kind = e.target.closest && e.target.closest('select[name="h_kind"]');
    var mv = kind && kind.closest(".plan-hyp") && kind.closest(".plan-hyp").querySelector("[data-plan-mv]");
    if (mv) mv.hidden = kind.value !== "mediation";
    // and "Moderation" the field for the moderator (stage 2 of the drawing, model.js)
    var wv = kind && kind.closest(".plan-hyp") && kind.closest(".plan-hyp").querySelector("[data-plan-wv]");
    if (wv) wv.hidden = kind.value !== "moderation";
    // a descriptive assumption names one variable only, the measured one (study_plan.ONE_VARIABLE)
    var ivField = kind && kind.closest(".plan-hyp") && kind.closest(".plan-hyp").querySelector("[data-plan-iv]");
    if (ivField) ivField.hidden = kind.value === "descriptive";
    // the names of the two variables follow the kind (study_plan.roles: Variable A/B, Gruppen/Verglichen wird, ...)
    var named = document.querySelector("[data-plan-roles]");
    if (kind && named && kind.closest(".plan-hyp")) {
      var all = JSON.parse(named.textContent || "{}"), names = all[kind.value] || all[""] || {};
      kind.closest(".plan-hyp").querySelectorAll("[data-role]").forEach(function (span) {
        var text = names[span.getAttribute("data-role")];
        if (!text) return;
        span.textContent = text;
        var sel = span.parentNode.querySelector("select");
        if (sel) sel.setAttribute("aria-label", text);
      });
    }
    // the direction is named by the kind: "positiv/negativ" for a relationship, "A größer/kleiner" for groups (X14)
    var dirs = document.querySelector("[data-plan-dirs]");
    if (kind && dirs && kind.closest(".plan-hyp")) {
      var labels = (JSON.parse(dirs.textContent || "{}"))[kind.value] || {};
      var dir = kind.closest(".plan-hyp").querySelector('select[name="h_dir"]');
      if (dir) Array.prototype.forEach.call(dir.options, function (o) { if (labels[o.value]) o.textContent = labels[o.value]; });
    }
    if (kind && kind.closest(".plan-hyp")) vars(kind.closest(".plan-hyp"));
    var row = e.target.closest && e.target.closest('select[name="h_kind"], select[name="h_analysis"]');
    if (row && row.closest(".plan-hyp")) fields(row.closest(".plan-hyp"));
  });
  document.querySelectorAll(".plan-hyp").forEach(vars);
  // UI/UX audit 2026-10-07, W10: no power analysis for "offen" and "nur beschreiben" (the values stay), and the
  // estimation of the structural equation model only while a hypothesis uses it
  function fields(row) {
    var kind = row && row.querySelector('select[name="h_kind"]'), method = row && row.querySelector('select[name="h_analysis"]');
    var power = row && row.querySelector("[data-plan-power]");
    // the automatic method is "nur beschreiben" only for "offen" and "beschreibende Annahme" (study_plan.suggest)
    var untested = !!kind && (kind.value === "open" || kind.value === "descriptive");  // study_plan.UNTESTED
    if (power && kind && method) power.hidden = untested || method.value === "describe";
    // an open question shows neither direction nor method (UI/UX audit 2026-10-09, X14); the values stay
    var dirField = row && row.querySelector("[data-plan-dir]"), methodField = row && row.querySelector(".plan-method");
    if (kind && dirField) dirField.hidden = untested;
    if (kind && methodField) methodField.hidden = untested;
    var sem = document.querySelector("[data-plan-sem]");
    if (sem) {
      sem.hidden = !Array.prototype.some.call(document.querySelectorAll(".plan-hyp"), function (r) {
        var k = r.querySelector('select[name="h_kind"]'), m = r.querySelector('select[name="h_analysis"]');
        return (k && (k.value === "mediation" || k.value === "effect" || k.value === "moderation")) || (m && m.value === "sem");
      });
    }
  }
  document.addEventListener("click", function (e) {
    if (e.target.closest && e.target.closest(".plan-hyps [data-row-remove]")) setTimeout(function () { fields(null); }, 0);
  });
  // "Als Stichprobenziel übernehmen" of the power analysis (PA1): the number goes into the field, which saves
  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("[data-plan-take-target]");
    var field = b && b.closest("form") && b.closest("form").querySelector('input[name="sample_target"]');
    if (!field) return;
    field.value = b.getAttribute("data-plan-take-target");
    field.dispatchEvent(new Event("change", { bubbles: true }));
    b.hidden = true;
  });

  var data = document.querySelector("[data-plan-finder-data]");
  var box = document.querySelector("[data-plan-finder]");
  if (!data || !box) return;
  var finder = JSON.parse(data.textContent || "{}");
  var form = box.closest("form");
  // several goals (ticks, Ralf 2026-10-06): one suggestion per ticked goal
  var goals = form ? form.querySelectorAll('input[name="goal"]') : [], design = form && form.querySelector('select[name="design"]');
  if (!goals.length || !design) return;
  function ticked() {
    return Array.prototype.filter.call(goals, function (g) { return g.checked && finder[g.value]; });
  }
  function draw() {
    var picked = ticked();
    if (!picked.length) { box.innerHTML = '<p class="muted small">' + de_en("Mit dem Erkenntnisziel schlägt Askurious ein passendes Design vor.", "With the research goal, Askurious suggests a suitable design.") + "</p>"; return; }
    box.innerHTML = picked.map(function (g) {
      var f = finder[g.value], label = g.parentNode.textContent.trim();
      var where = f.url ? '<a href="' + esc(f.url) + '">' + esc(f.where) + "</a>" : esc(f.where);
      var html = '<p class="muted small"><strong>' + esc(label) + ": " + esc(f.name) + ".</strong> " + esc(f.text) +
                 ' <span class="hint">' + de_en("In Askurious: ", "In Askurious: ") + where + ".</span>";
      if (design.value && design.value !== f.design) {
        var chosen = design.options[design.selectedIndex].text;
        html += " " + de_en("Gewählt ist „{name}“; das kann gute Gründe haben.", "“{name}” is chosen; there may be good reasons for this.").replace("{name}", function () { return esc(chosen); }) + " " +
                '<button type="button" class="button button-secondary button-small plan-finder-take" data-plan-take="' +
                esc(f.design) + '">' + de_en("„{name}“ übernehmen", "Use “{name}”").replace("{name}", function () { return esc(f.name); }) + "</button>";
      }
      return html + "</p>";
    }).join("");
  }
  function take(value) {
    design.value = value;
    design.dispatchEvent(new Event("change", { bubbles: true }));  // saves where the form saves by itself
  }
  Array.prototype.forEach.call(goals, function (g) {
    g.addEventListener("change", function () {
      var f = g.checked && finder[g.value];
      if (f && !design.value) take(f.design);
      draw();
    });
  });
  design.addEventListener("change", draw);
  box.addEventListener("click", function (e) {
    var b = e.target.closest("[data-plan-take]");
    if (b) take(b.getAttribute("data-plan-take"));
  });
})();
