// Administration and the organisation's pages: the period of an account and the dashboard of the surveys
// (architecture review 2026-11-29, E9). Loaded only by those pages after app.js, whose helpers it uses (de_en, flash,
// csrfToken ...). The code is moved unchanged from app.js.

// The period of an account (select valid_mode, Ralf 2026-10-18): the number only for months or weeks, the date only
// for "bis zum Datum"; without scripts both stay. In "Person hinzufügen" of the platform the user types follow the
// chosen organisation (data-org on each option): before, the types of all organisations stood there, and a type of
// another one silently moved the new account there (admin.new_account).
(function () {
  document.querySelectorAll("form select[name=valid_mode]").forEach(function (mode) {
    var form = mode.form;
    var n = form.querySelector("input[name=valid_n]");
    var date = form.querySelector("input[name=valid_date]");
    function update() {
      if (n) n.hidden = mode.value !== "m" && mode.value !== "w";
      if (date) date.hidden = mode.value !== "d";
    }
    mode.addEventListener("change", update);
    update();
  });
  document.querySelectorAll("form select[name=org]").forEach(function (org) {
    var types = org.form.querySelector("select[name=account_type]");
    if (!types || !types.querySelector("option[data-org]")) return;
    function update() {
      var options = Array.prototype.slice.call(types.options);
      options.forEach(function (o) {
        var off = o.dataset.org !== undefined && o.dataset.org !== org.value;
        o.hidden = off;
        o.disabled = off;
      });
      var current = types.options[types.selectedIndex];
      if (!current || current.disabled) {
        var pick = options.filter(function (o) { return !o.disabled && o.dataset.orgDefault !== undefined; })[0] ||
                   options.filter(function (o) { return !o.disabled; })[0];
        if (pick) pick.selected = true;
      }
    }
    org.addEventListener("change", update);
    update();
  });
})();

// The dashboard of Administration > Befragungen (app/admin/stats.py, Ralf 2026-10-17): a period chosen in the switch or
// the field "seit" swaps the dashboard and the list below in place, without reloading the page, and keeps the address;
// both are fetched anew every minute while the page is in view. Without fetch the links and the form work as before.
(function () {
  var dash = document.querySelector("[data-admin-dash]");
  if (!dash || !window.fetch || !window.DOMParser) return;
  var busy = false;
  function load(url, push) {
    if (busy) return Promise.resolve();
    busy = true;
    return fetch(url, { credentials: "same-origin", headers: { "X-Requested-With": "fetch" } }).then(function (r) {
      if (!r.ok || r.redirected) throw new Error(r.status);
      return r.text();
    }).then(function (html) {
      var doc = new DOMParser().parseFromString(html, "text/html");
      ["[data-admin-dash]", "#befragungen"].forEach(function (sel) {
        var fresh = doc.querySelector(sel), here = document.querySelector(sel);
        if (fresh && here) here.replaceWith(fresh);
      });
      if (push) history.replaceState(null, "", url);
    }).catch(function () {
      if (push) window.location.href = url;  // the plain page then
    }).then(function () { busy = false; });
  }
  document.addEventListener("click", function (e) {
    var link = e.target.closest && e.target.closest("[data-admin-dash-link]");
    if (!link || e.ctrlKey || e.metaKey || e.shiftKey || e.button) return;
    e.preventDefault();
    load(link.href, true);
  });
  document.addEventListener("submit", function (e) {
    var form = e.target.closest && e.target.closest("[data-admin-dash-form]");
    if (!form) return;
    e.preventDefault();
    load(form.action + "?" + new URLSearchParams(new FormData(form)).toString(), true);
  });
  setInterval(function () {
    var field = document.activeElement;
    // not while someone types in the date or the search of the list
    if (document.hidden || (field && field.closest && field.closest("[data-admin-dash], #befragungen") && field.matches("input"))) return;
    load(window.location.href, false);
  }, 60000);
})();

// A field with data-clear-placeholder shows its example only until someone clicks into it (blog draft, app/blog.py).
document.addEventListener("focusin", function (e) {
  if (e.target.matches && e.target.matches("[data-clear-placeholder]")) e.target.placeholder = "";
});
