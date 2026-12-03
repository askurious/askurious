// Dashboard designer (templates/boards/designer.html). The form saves by itself and comes back anew with every
// save ("Forms that save by themselves", data-autosave-redraw); here is what only the designer has: rows ordered
// with the arrows or by dragging, tiles taken off or added, and the preview next to the form, which asks for the
// new state after every save and reports tiles dragged or removed in it. The list to tick ("Auswählen") stands in
// the left column with the tiles; every element not yet on the dashboard stands below them with a "+" (no list to tick,
// Ralf 2026-10-03). The name stands in the right column and belongs to the form (form="board-form").
(function () {
  var page = document.querySelector("[data-board-designer]");
  if (!page) return;
  // the columns scroll on their own (app.css): they reach from where they start down to the footer
  function boardTop() { page.style.setProperty("--board-top", Math.round(page.getBoundingClientRect().top + window.scrollY) + "px"); }
  boardTop();
  window.addEventListener("resize", boardTop);
  var wrap = page.querySelector("[data-board-form-wrap]"), frame = page.querySelector("[data-board-frame]");
  // the preview at the width of the link on a wide screen, scaled into its column (V82): the same grid of tiles
  var box = page.querySelector("[data-board-box]"), WIDE = 1220;
  function fitPreview() {
    if (!box || !frame) return;
    // scaled down to the box as a page preview, the whole dashboard in view (UI/UX audit 2026-10-09, X66: at 0.7
    // a third was cut off): never below 0.5, the page is then drawn a little narrower, still in the columns of a
    // wide screen; it never scrolls sideways
    var s = Math.max(0.5, Math.min(1, box.clientWidth / WIDE));
    frame.style.width = (box.clientWidth / s) + "px";
    frame.style.height = (box.clientHeight / s) + "px";
    frame.style.transform = s < 1 ? "scale(" + s + ")" : "";
  }
  fitPreview();
  window.addEventListener("resize", fitPreview);

  function form() { return wrap.querySelector("form"); }
  function rows() { return Array.prototype.slice.call(wrap.querySelectorAll(".board-row")); }
  function setOrder() { form().elements.order.value = rows().map(function (r) { return r.dataset.key; }).join(","); }
  function refreshPreview() {
    try {
      if (frame.contentWindow && frame.contentWindow.boardRefresh) frame.contentWindow.boardRefresh();
      else frame.contentWindow.location.reload();
    } catch (e) { frame.src = frame.src; }  // eslint-disable-line no-self-assign -- loads the frame again
  }
  // the form was changed without typing or a click in it (a drag, the preview): it is sent as after any change
  function send() { form().dispatchEvent(new Event("input", { bubbles: true })); }
  wrap.addEventListener("autosave:saved", refreshPreview);

  function take(row) {  // off the dashboard (its "pick" goes with the row): an element comes back below, a heading or text is gone
    row.remove(); setOrder(); send();
  }
  // the buttons only change the form: a click on a button of the form sends it (the shared part)
  page.addEventListener("click", function (e) {
    var button = e.target.closest("button");
    if (!button || !wrap.contains(button)) return;
    var row = button.closest(".board-row");
    if (button.dataset.boardMove && row) {
      var other = button.dataset.boardMove === "up" ? row.previousElementSibling : row.nextElementSibling;
      if (!other) return;
      if (button.dataset.boardMove === "up") row.parentNode.insertBefore(row, other); else row.parentNode.insertBefore(other, row);
      setOrder(); send();
    } else if (button.hasAttribute("data-board-remove") && row) {
      take(row);
    } else if (button.dataset.boardAdd) {
      // a heading or a text: a tile with a key of its own, at the end
      var key = "text:" + Math.random().toString(36).slice(2, 10).replace(/[^a-z0-9]/g, "x").padEnd(6, "0");
      [["pick", key], ["kind-" + key, button.dataset.boardAdd]].forEach(function (pair) {
        var input = document.createElement("input");
        input.type = "hidden"; input.name = pair[0]; input.value = pair[1];
        form().appendChild(input);
      });
      send();
    } else if (button.dataset.boardInclude) {  // "+" of an element below: a tile at the end
      var pickIt = document.createElement("input");
      pickIt.type = "hidden"; pickIt.name = "pick"; pickIt.value = button.dataset.boardInclude;
      form().appendChild(pickIt);
      button.disabled = true;
      send();
    }
  });

  // a tile was dragged to another place in the preview (static/board.js)
  window.addEventListener("message", function (e) {
    if (e.origin !== location.origin || e.source !== frame.contentWindow || !e.data) return;
    if (form().querySelector(".board-fieldset").disabled) return;
    if (e.data.type === "board-order" && Array.isArray(e.data.keys)) {
      form().elements.order.value = e.data.keys.join(",");
      Object.keys(e.data.starts || {}).forEach(function (key) {  // the column each tile begins in
        var select = form().elements["x-" + key];
        if (!select) return;
        var value = String(e.data.starts[key]);
        if (!Array.prototype.some.call(select.options, function (o) { return o.value === value; })) return;
        select.value = value;
      });
      send();
    } else if (e.data.type === "board-remove") {  // the x of a tile in the preview
      var row = rows().filter(function (r) { return r.dataset.key === e.data.key; })[0];
      if (row) take(row);
    }
  });

  var line = null;
  function target(y) {
    var list = rows().filter(function (r) { return !r.classList.contains("is-dragged"); });
    for (var i = 0; i < list.length; i++) {
      var box = list[i].getBoundingClientRect();
      if (y < box.top + box.height / 2) return list[i];
    }
    return null;
  }
  pointerDrag({
    source: function (el) {
      var handle = el.closest && el.closest(".board-row .drag-handle");
      return handle && !form().querySelector(".board-fieldset").disabled ? { el: handle.closest(".board-row") } : null;
    },
    start: function (d) {
      d.el.classList.add("is-dragged");
      d.ghost = document.createElement("div");
      d.ghost.textContent = d.el.querySelector(".board-row-name").textContent.trim();
      line = document.createElement("li");
      line.className = "board-drop-line";
    },
    move: function (d) { d.el.parentNode.insertBefore(line, target(d.y)); },
    drop: function (d) {
      if (line && line.parentNode) { line.parentNode.insertBefore(d.el, line); setOrder(); send(); }
    },
    end: function (d) { d.el.classList.remove("is-dragged"); if (line) line.remove(); line = null; },
  });
})();
