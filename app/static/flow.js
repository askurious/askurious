// Ablauf page, an end: its triggers are cards (flow/index.html, case_card). The fields of a card follow its
// trigger, a trigger "Teilquote voll" lists the Teilquoten of the quota chosen, cards move up, and "+ Auslöser"
// adds one from the template. The order of the cards in the form is the order the triggers are checked in.
(function () {
  var page = document.querySelector("[data-flow-page]");
  if (!page) return;
  var data = document.querySelector("[data-quota-cells]");
  var cells = {};
  try { cells = JSON.parse(data ? data.textContent : "{}"); } catch (err) { /* no list: the server's stays */ }

  function show(card) {
    var when = card.querySelector("[data-case-when]").value;
    card.querySelectorAll("[data-case-show]").forEach(function (el) {
      el.hidden = el.getAttribute("data-case-show").split(" ").indexOf(when) < 0;
    });
  }
  // keep: the Teilquoten ticked so far stay ticked (the whole list of the same quota is asked for)
  function listCells(card, keep) {
    var select = card.querySelector("[data-case-quota]"), box = card.querySelector("[data-case-cells]");
    if (!select || !box) return;
    var ticked = keep ? Array.prototype.map.call(box.querySelectorAll("input:checked"), function (input) { return input.value; }) : [];
    var more = card.querySelector("[data-case-all]");
    if (more) more.hidden = true;
    box.textContent = "";
    (cells[select.value] || []).forEach(function (cell) {
      var label = document.createElement("label"), input = document.createElement("input");
      label.className = "check";
      input.type = "checkbox";
      input.name = box.dataset.name;
      input.value = cell[0];
      input.checked = ticked.indexOf(cell[0]) >= 0;
      label.appendChild(input);
      label.appendChild(document.createTextNode(" " + cell[1]));
      box.appendChild(label);
    });
  }
  function removable(list) {
    var cards = list.querySelectorAll("[data-case]");
    cards.forEach(function (card) {
      var remove = card.querySelector("[data-case-remove]");
      if (remove) remove.hidden = cards.length < 2;
    });
  }
  function changed(list) {
    var form = list.closest("form");
    if (form) form.dispatchEvent(new Event("input", { bubbles: true }));  // the form counts as changed (dirty guard)
  }

  page.addEventListener("change", function (e) {
    var card = e.target.closest("[data-case]");
    if (!card) return;
    if (e.target.matches("[data-case-when]")) show(card);
    if (e.target.matches("[data-case-quota]")) listCells(card);
  });
  page.addEventListener("click", function (e) {
    var up = e.target.closest("[data-case-up]"), add = e.target.closest("[data-case-add]"), all = e.target.closest("[data-case-all]");
    if (all) {
      listCells(all.closest("[data-case]"), true);
    } else if (up) {
      var card = up.closest("[data-case]"), before = card.previousElementSibling;
      if (before && before.matches("[data-case]")) {
        card.parentNode.insertBefore(card, before);
        changed(card.parentNode);
      }
    } else if (add) {
      var list = add.closest("[data-cases]"), template = list.querySelector("[data-case-template]");
      var next = 0;
      list.querySelectorAll('input[name="case"]').forEach(function (input) { next = Math.max(next, parseInt(input.value, 10) + 1 || 0); });
      var holder = document.createElement("div");
      holder.innerHTML = template.innerHTML.replace(/__K__/g, String(next));
      var fresh = holder.firstElementChild, number = fresh.querySelector('input[name="case' + next + '_id"]');
      if (number) number.value = "c" + Math.random().toString(16).slice(2, 8).padEnd(6, "0");
      fresh.open = true;
      list.insertBefore(fresh, template);
      show(fresh);
      removable(list);
      changed(list);
      fresh.querySelector("[data-case-when]").focus();
    }
  });
})();

// Ablauf page: drag blocks and groups before/after another node or into a group; and drag a new element from
// „Hinzufügen“ to its place: between two nodes, into a group, or (loop, randomizer, condition) onto a block,
// which then goes into the new element
(function () {
  var page = document.querySelector("[data-flow-page]");
  if (!page) return;
  var csrf = csrfToken();
  var url = page.dataset.placeUrl, dragged = null, target = null, mode = null;
  var adding = null;  // the kind of new element on its way from „Hinzufügen“ (pointerDrag)
  // what holds blocks, and what the block under the pointer is told then
  var HOLDS = { loop: de_en("kommt in die neue Schleife", "goes into the new loop"), rand: de_en("kommt in die neue Randomisierung", "goes into the new randomisation"),
                branch: de_en("kommt in „dann“ der neuen Bedingung", "goes into “then” of the new condition") };
  function clear() {
    page.querySelectorAll(".drop-before, .drop-after, .drop-into, .drop-wrap").forEach(function (n) {
      n.classList.remove("drop-before", "drop-after", "drop-into", "drop-wrap");
      n.removeAttribute("data-drop-note");
    });
  }
  // Where a drop at this element and height goes: sets target and mode and marks the place. Decided afresh on
  // every move: never drop on a stale target.
  function aim(el, y) {
    clear();
    target = null; mode = null;
    if (!el || !el.closest || !page.contains(el)) return;
    function set(t, m, mark) { target = t; mode = m; mark.classList.add("drop-" + m); }
    var held = dragged;  // the node being moved; none while a new element comes in
    var empty = el.closest(".fl-empty");
    var node = el.closest(".fl-node");
    var slot = el.closest(".fl-slot");
    var slotList = slot ? slot.querySelector(":scope > .fl-list") : null;  // the „wenn“ field has no list
    if (empty && !(held && held.contains(empty))) {
      set(empty.parentNode.dataset.parent, "into", slotList ? slot : (empty.classList.contains("fl-root-end") ? empty : empty.parentNode.parentNode));
      return;
    }
    if (!node && el.classList.contains("fl-root")) {  // in the gap between two nodes: the nearer one
      var rows = el.querySelectorAll(":scope > .fl-node"), after = true;
      for (var i = 0; i < rows.length && !node; i++) {
        if (y < rows[i].getBoundingClientRect().top) { node = rows[i]; after = false; }
      }
      node = node || rows[rows.length - 1];
      if (node && node !== held) set(node.dataset.nid, after ? "after" : "before", node);
      return;
    }
    if (!node || node === held || (held && held.contains(node))) return;
    if (slotList && node.contains(slot) && !(held && slot.contains(held))) {  // over „dann“/„sonst“ of a condition
      set(slotList.dataset.parent, "into", slot);
      return;
    }
    var box = node.querySelector(".fl-head").getBoundingClientRect();
    if (node.dataset.group === "1" && y > box.bottom) set(node.dataset.nid, "into", node);
    else if (adding && HOLDS[adding] && node.hasAttribute("data-wrap") && y > box.top + box.height * 0.3 && y < box.bottom - box.height * 0.3) {
      set(node.dataset.nid, "wrap", node);  // onto a block: it goes into the new element
      node.setAttribute("data-drop-note", HOLDS[adding]);
    }
    else if (y < box.top + box.height / 2) set(node.dataset.nid, "before", node);
    else set(node.dataset.nid, "after", node);  // also over the „wenn“ field: after the condition
  }
  function send(to, data) {
    var body = new FormData();
    body.append("csrf_token", csrf);
    Object.keys(data).forEach(function (k) { body.append(k, data[k]); });
    postAndGo(to, body);
  }

  // A node is moved by its head, with the pointer: mouse, pen and finger alike (pointerDrag in app.js, as the
  // questionnaire editor and the cards of „Hinzufügen“ below); the browser's own drag and drop had no touch (E24).
  // Buttons, links and fields in the head keep their click.
  var CONTROLS = "button, input, select, textarea, label, summary, a.button, [contenteditable=true]";  // as in the questionnaire
  pointerDrag({
    source: function (el) {
      if (!el || !el.closest || el.closest(CONTROLS)) return null;
      var head = el.closest(".fl-head"), node = head && head.closest(".fl-node");
      return node && node.hasAttribute("data-drag") && page.contains(node) ? { el: node } : null;
    },
    start: function (d) {
      dragged = d.el;
      d.el.classList.add("is-dragged");
      page.classList.add("dragging");
      var title = d.el.querySelector(".fl-head .fl-title") || d.el.querySelector(".fl-head");
      d.ghost = document.createElement("div");
      d.ghost.textContent = title ? title.textContent.replace(/\s+/g, " ").trim().slice(0, 60) : "";
    },
    move: function (d) { aim(document.elementFromPoint(d.x, d.y), d.y); },
    drop: function (d) { if (target) send(url.replace("__NID__", d.el.dataset.nid), { target: target, mode: mode }); },
    end: function (d) {
      d.el.classList.remove("is-dragged"); page.classList.remove("dragging"); clear(); dragged = null;
    },
  });

  // A card of „Hinzufügen“: a click adds the element at the end (the form), dragging puts it where it is dropped
  var form = page.querySelector("[data-flow-add]");
  if (!form) return;
  pointerDrag({
    source: function (el) {
      var card = el.closest && el.closest(".fl-add");
      return card && form.contains(card) ? { el: card, kind: card.value } : null;
    },
    start: function (d) {
      adding = d.kind;
      d.el.classList.add("is-dragged");
      page.classList.add("dragging");
      d.ghost = document.createElement("div");
      d.ghost.textContent = d.el.querySelector("span").textContent + " " + d.el.querySelector("strong").textContent;
    },
    move: function (d) { aim(document.elementFromPoint(d.x, d.y), d.y); },
    drop: function (d) { if (target) send(form.action, { kind: d.kind, target: target, mode: mode }); },
    end: function (d) {
      d.el.classList.remove("is-dragged"); page.classList.remove("dragging"); clear(); adding = null;
    },
  });
})();

// Ablauf page: after an action the page comes back at the element it was about (?at=<id>), marked briefly
(function () {
  var page = document.querySelector("[data-flow-page]");
  if (!page) return;
  var at = page.dataset.at && document.getElementById("node-" + page.dataset.at);
  if (at) {
    at.scrollIntoView({ block: "center" });
    at.classList.add("is-here");
    setTimeout(function () { at.classList.remove("is-here"); }, 2500);
    // the keyboard stays where the action was: on the same move if it is still possible, else on the row. A hidden
    // button takes no focus, so the next one is tried.
    if (document.activeElement !== document.body) return;
    var own = Array.prototype.filter.call(at.querySelectorAll("[data-move], .fl-title, summary"), function (el) {
      return el.closest(".fl-node") === at && !el.disabled;
    });
    own.filter(function (el) { return el.dataset.move === page.dataset.did; }).concat(own).some(function (el) {
      el.focus({ preventScroll: true });
      return document.activeElement === el;
    });
  }
})();

// The eye beside the value of a web service's header (flow/_webservice.html): covered or readable, and how it is saved.
// It shows only what stands in the field; a value saved covered does not come to the page at all.
document.addEventListener("click", function (e) {
  var toggle = e.target.closest && e.target.closest("[data-secret-toggle]");
  if (!toggle) return;
  e.preventDefault();
  var box = toggle.closest(".secret-field"), input = box.querySelector("input[name=secret]");
  var readable = input.type === "password";
  input.type = readable ? "text" : "password";
  box.querySelector("input[name=secret_visible]").value = readable ? "1" : "";
  toggle.setAttribute("aria-pressed", readable ? "true" : "false");
  var says = readable ? toggle.dataset.hide : toggle.dataset.show;
  toggle.setAttribute("aria-label", says);
  toggle.title = says;
  box.querySelector("[data-eye=on]").hidden = !readable;
  box.querySelector("[data-eye=off]").hidden = readable;
  input.dispatchEvent(new Event("change", { bubbles: true }));
});

// The test call of a web service (flow/_webservice.html): the page is sent and comes back with the result, which can
// take as long as the time limit. Until then it says so, and a second click sends nothing.
(function () {
  var running = false;
  document.addEventListener("click", function (e) {
    var button = e.target.closest && e.target.closest("[data-ws-test]");
    if (!button) return;
    if (running) { e.preventDefault(); return; }
    running = true;
    button.setAttribute("aria-disabled", "true");
    var note = button.parentNode.querySelector("[data-ws-running]");
    if (note) note.hidden = false;
  });
  window.addEventListener("pageshow", function (e) {
    if (e.persisted) location.reload();  // back from the browser's memory: not with a call that seems to run
  });
  var result = document.querySelector("[data-ws-result]");
  if (result) setTimeout(function () { result.scrollIntoView({ block: "center" }); }, 150);  // after the jump to the element
})();
