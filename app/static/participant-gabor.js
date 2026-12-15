// Gabor-Granger (items/gabor_granger.py): the prices of the ladder one after the other on the same page. The middle
// price first, after "buy" a higher one, after "not buy" a lower one (binary search, gabor_granger_analysis.path);
// "buy" on the five-point scale is the top-2 box. Without this script every price stands in the list. The answers
// already given stay visible and can be changed; a change asks the search anew, and prices it no longer reaches lose
// their answer. The field i<id>_adaptive tells the server to keep only the answers on the path.
(function () {
  document.querySelectorAll("[data-gg]").forEach(function (root) {
    var cfg = JSON.parse(root.querySelector("[data-gg-config]").textContent);
    var rows = Array.prototype.slice.call(root.querySelectorAll("[data-gg-row]"));
    var done = root.querySelector("[data-gg-done]");
    var list = root.querySelector("[data-gg-list]");
    var flag = document.createElement("input");
    flag.type = "hidden";
    flag.name = "i" + root.dataset.gg + "_adaptive";
    flag.value = "1";
    root.appendChild(flag);
    if (list) list.hidden = true;

    function code(row) {
      var checked = row.querySelector("input:checked");
      return checked ? parseInt(checked.value, 10) : null;
    }
    function buys(c) { return cfg.answer === "yesno" ? c === 1 : c >= cfg.top; }

    function update(moved) {
      var lo = 0, hi = cfg.n - 1, onPath = {}, complete = true, current = null;
      while (lo <= hi) {
        var mid = Math.floor((lo + hi) / 2), c = code(rows[mid]);
        onPath[mid] = true;
        if (c === null) { complete = false; current = rows[mid]; break; }
        if (buys(c)) lo = mid + 1; else hi = mid - 1;
      }
      rows.forEach(function (row, i) {
        row.hidden = !onPath[i];
        if (!onPath[i]) row.querySelectorAll("input:checked").forEach(function (r) { r.checked = false; });
      });
      done.hidden = !complete;
      if (moved && current) current.scrollIntoView({ block: "nearest", behavior: "smooth" });
      // pages with "auto_next" go on once the search is done (the radio groups hidden off the path stay empty)
      if (moved && complete) root.dispatchEvent(new CustomEvent("item:complete", { bubbles: true }));
    }
    root.addEventListener("change", function (e) {
      if (e.target.closest("[data-gg-row]")) update(true);
    });
    update(false);
  });
})();
