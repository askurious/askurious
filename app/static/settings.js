// The settings of a survey and the wizard (surveys/detail.html, wizard/step.html): the image style and the languages
// (architecture review 2026-11-29, E9). Loaded only by those pages after app.js, whose helpers it uses (de_en, flash,
// csrfToken ...). The code is moved unchanged from app.js.

// Image style picker: every tile starts with a random research context; every 3 s one random
// tile fades to a different context (no rotation with "reduce motion"). The tiles are looked up anew each
// time: a save on the settings page draws the group again, and the old tiles are gone then.
(function () {
  function tiles() {
    return Array.prototype.slice.call(document.querySelectorAll("[data-style-frame]"))
      .filter(function (f) { return f.querySelectorAll("img").length > 1; });
  }
  function show(frame, index) {
    frame.querySelectorAll("img").forEach(function (img, i) { img.classList.toggle("on", i === index); });
    frame.dataset.current = index;
  }
  function start(frames) {  // tiles not seen before (the first ones, or drawn again): a random context each
    frames.forEach(function (f) { if (f.dataset.current == null) show(f, Math.floor(Math.random() * f.querySelectorAll("img").length)); });
  }
  if (!tiles().length) return;
  start(tiles());
  if (window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  var last = null;
  setInterval(function () {
    if (document.hidden) return;
    var frames = tiles();
    start(frames);
    if (!frames.length) return;
    var choices = frames.filter(function (f) { return f !== last; });
    var frame = choices[Math.floor(Math.random() * choices.length)];
    var n = frame.querySelectorAll("img").length, current = parseInt(frame.dataset.current, 10) || 0;
    show(frame, (current + 1 + Math.floor(Math.random() * (n - 1))) % n);  // always a different context
    last = frame;
  }, 3000);
})();

// Image style: choosing a style fills the description; editing it switches to "custom" (highlighted)
(function () {
  var form = document.querySelector("[data-style-form]");
  if (!form) return;
  var text = form.querySelector("[data-style-text]");
  var customCard = form.querySelector("[data-custom-card]");
  var customRadio = customCard.querySelector("input");
  var ownText = customRadio.checked ? text.value : "";
  form.querySelectorAll('input[name="key"]').forEach(function (radio) {
    radio.addEventListener("change", function () {
      if (radio === customRadio) { if (ownText) text.value = ownText; return; }
      text.value = radio.dataset.prompt || "";
    });
  });
  text.addEventListener("input", function () {
    var chosen = form.querySelector('input[name="key"]:checked');
    ownText = text.value;
    if (chosen !== customRadio && text.value !== (chosen ? chosen.dataset.prompt : "")) {
      customRadio.checked = true;
      customCard.classList.remove("just-switched");
      void customCard.offsetWidth;  // restart the highlight animation
      customCard.classList.add("just-switched");
    }
  });
})();

// Languages (surveys/_fields_languages.html): the source language offers only the ticked languages; once the
// questionnaire has an element, choosing another one asks first, before the form saves (UI/UX audit 2026-10-05, V26).
(function () {
  document.addEventListener("change", function (e) {
    var box = e.target.closest && e.target.closest("fieldset#languages");
    if (!box || !e.target.matches('input[name="languages"]')) return;
    var pick = box.querySelector("[data-lang-default]");
    if (!pick) return;
    var ticked = {};
    box.querySelectorAll('input[name="languages"]:checked').forEach(function (c) { ticked[c.value] = true; });
    Array.prototype.forEach.call(pick.options, function (o) {
      var on = ticked[o.value] || o.selected;  // the source language stays until another one is chosen
      o.hidden = o.disabled = !on;
    });
  }, true);
  var asked = false;
  document.addEventListener("change", function (e) {
    var pick = e.target;
    if (!pick.matches || !pick.matches("select[data-lang-default][data-lang-confirm]") || asked) return;
    var before = pick.getAttribute("data-was") || pick.querySelector("option[selected]").value;
    if (pick.value === before) return;
    e.stopPropagation();  // the form saves only after the answer
    var name = pick.options[pick.selectedIndex].text;
    askConfirm({ title: de_en("Ausgangssprache wechseln?", "Change the source language?"), ok: de_en("In " + name + " bearbeiten", "Edit in " + name),
                 note: de_en("Der Fragebogen wird dann in " + name + " bearbeitet; die anderen Sprachen gelten als Übersetzungen davon.",
                             "The questionnaire is then edited in " + name + "; the other languages count as translations of it.") }).then(function (yes) {
      if (!yes) { pick.value = before; return; }
      pick.setAttribute("data-was", pick.value);
      asked = true;
      pick.dispatchEvent(new Event("change", { bubbles: true }));
      asked = false;
    });
  }, true);
})();
