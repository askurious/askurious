// The interviewee's own screen (app/interview/screen.py, templates/interview/screen.html). Without a bound device the
// key after "#" goes once in the body of a POST and leaves the address bar, so that it reaches no server log. Bound:
// the page asks every few seconds what it shows ("wait", "task-<id>-<rev>", "ended") and loads anew when that changes;
// the task's answer is sent without leaving the page and may be sent again while the task stays released.
(function () {
  var box = document.querySelector("[data-ivs]");
  if (!box) return;
  var open = box.querySelector("[data-ivs-open]");
  if (open) {
    var key = (window.location.hash || "").replace(/^#/, "");
    if (key) {
      history.replaceState(null, "", window.location.pathname);
      open.querySelector("[data-ivs-key]").value = key;
      open.querySelector("[data-ivs-opening]").hidden = false;
      open.submit();
    } else {
      open.querySelector("[data-ivs-nokey]").hidden = false;
    }
    return;
  }
  var current = box.getAttribute("data-key"), every = (parseInt(box.getAttribute("data-poll"), 10) || 2) * 1000;
  function ended() {
    var t = document.querySelector("template[data-ivs-ended]");
    box.innerHTML = t ? t.innerHTML : "";
  }
  if (current === "ended") return;
  function ask() {
    fetch(box.getAttribute("data-state"), { credentials: "same-origin", headers: { "X-Requested-With": "fetch" } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (d && d.key && d.key !== current) {
          if (d.key === "ended") { ended(); return; }
          window.location.reload();
          return;
        }
        setTimeout(ask, document.hidden ? every * 3 : every);
      })
      .catch(function () { setTimeout(ask, every * 2); });
  }
  setTimeout(ask, every);
  var form = box.querySelector("[data-ivs-form]");
  if (!form) return;
  var note = form.querySelector("[data-ivs-note]");
  function say(text, bad) {
    note.textContent = text;
    note.hidden = !text;
    note.classList.toggle("p-error", !!bad);
  }
  // each question with its own message, linked to its inputs, as a page of a questionnaire shows them (participant.js,
  // blockPages mark); two or more: the box above that names them (messageSummary), else the focus to the gap
  function unmark() {
    var gone = [];
    form.querySelectorAll("[data-ivs-message]").forEach(function (el) { gone.push(el.id); el.remove(); });
    form.querySelectorAll(".p-item.has-error").forEach(function (el) {
      el.querySelectorAll("input:not([type=hidden]), textarea, select").forEach(function (input) {
        var ids = (input.getAttribute("aria-describedby") || "").split(" ").filter(function (x) { return x && gone.indexOf(x) < 0; });
        if (ids.length) input.setAttribute("aria-describedby", ids.join(" ")); else input.removeAttribute("aria-describedby");
        input.removeAttribute("aria-invalid");
      });
      el.classList.remove("has-error");
    });
    var old = form.querySelector("[data-summary]");
    if (old) old.remove();
  }
  function mark(errors) {
    var first = null;
    Object.keys(errors).forEach(function (id) {
      var item = form.querySelector("#i" + id);
      if (!item) return;
      item.classList.add("has-error");
      var msg = document.createElement("p");
      msg.className = "p-error"; msg.setAttribute("role", "alert"); msg.id = "msg" + id;
      msg.setAttribute("data-item-message", ""); msg.setAttribute("data-ivs-message", "");
      msg.textContent = errors[id];
      item.appendChild(msg);
      item.querySelectorAll("input:not([type=hidden]), textarea, select").forEach(function (input) {
        var ids = (input.getAttribute("aria-describedby") || "").split(" ").filter(Boolean);
        if (ids.indexOf(msg.id) < 0) input.setAttribute("aria-describedby", [msg.id].concat(ids).join(" "));
        input.setAttribute("aria-invalid", "true");
      });
      first = first || item;
    });
    var summary = typeof messageSummary === "function" ? messageSummary(form, form.querySelectorAll(".p-item.has-error")) : null;
    if (summary) {
      summary.scrollIntoView({ block: "start" });
      try { summary.focus({ preventScroll: true }); } catch (e) { summary.focus(); }
    } else if (first) {
      first.scrollIntoView({ block: "center" });
      if (typeof focusGap === "function") focusGap(first, first);
    }
    return !!first;
  }
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    unmark();
    var button = form.querySelector("button[type=submit]");
    if (button) button.disabled = true;
    fetch(form.getAttribute("action"), { method: "POST", body: new FormData(form), credentials: "same-origin", headers: { "X-Requested-With": "fetch" } })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { return { status: r.status, d: d || {} }; }); })
      .then(function (res) {
        if (button) button.disabled = false;
        if (res.d.ok) { say(box.getAttribute("data-sent")); return; }
        if (res.d.error === "ended") { ended(); return; }
        if (res.d.error === "closed") { say(box.getAttribute("data-closed"), true); return; }
        if (res.d.error === "invalid") {
          // the messages stand at their questions; the line under the form only when none could be placed
          if (mark(res.d.errors || {})) say(""); else say(box.getAttribute("data-fail"), true);
          return;
        }
        if (res.d.error === "empty") { say(box.getAttribute("data-empty"), true); return; }
        say(box.getAttribute("data-fail"), true);
      })
      .catch(function () { if (button) button.disabled = false; say(box.getAttribute("data-fail"), true); });
  });
})();
