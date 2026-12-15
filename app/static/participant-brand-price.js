// Brand and price trade-off (items/brand_price.py): the rounds on the page without reloading it. Every brand starts at
// its lowest price; the chosen one gets one step dearer, a brand chosen at its top price leaves; the rounds end when
// one brand is left, at the round limit or with "none of these" (brand_price_analysis.play, the same rules). The list
// of choices goes into the hidden field i<id>_seq, which the server replays; without this script every round is one
// sending of the page.
(function () {
  document.querySelectorAll("[data-bp]").forEach(function (root) {
    var cfg = JSON.parse(root.querySelector("[data-bp-config]").textContent);
    var seqField = root.querySelector("[data-bp-seq]");
    var round = root.querySelector("[data-bp-round]");
    var offers = root.querySelector("[data-bp-offers]");
    var count = root.querySelector("[data-bp-count]");
    var done = root.querySelector("[data-bp-done]");
    var undo = root.querySelector("[data-bp-undo]");
    var nojs = root.querySelector("[data-bp-nojs]");
    var countText = count ? count.textContent.replace(/\d+/, "{n}") : "";
    var seq = seqField.value ? seqField.value.split(",").map(Number) : [];
    if (nojs) nojs.hidden = true;

    function play(choices) {
      var n = cfg.brands.length, steps = [], active = [], kept = [], end = null, i;
      for (i = 0; i < n; i++) { steps.push(0); active.push(i + 1); }
      if (active.length <= 1) end = "one";
      for (i = 0; i < choices.length && end === null; i++) {
        var c = choices[i];
        if (c === 0 ? !cfg.none : active.indexOf(c) < 0) break;
        kept.push(c);
        if (c === 0) { end = "none"; break; }
        steps[c - 1] += 1;
        if (steps[c - 1] >= cfg.brands[c - 1].prices.length) active.splice(active.indexOf(c), 1);
        if (active.length <= 1) end = "one";
        else if (kept.length >= cfg.limit) end = "limit";
      }
      return { steps: steps, active: active, kept: kept, end: end };
    }

    // a button per offer, not a radio group: arrow keys change the selection of a radio group and fire "change",
    // which counted as a choice and started the next round (browser run 2026-12-15)
    function option(value, html) {
      var button = document.createElement("button");
      button.type = "button";
      button.className = "p-option p-bp-offer";
      button.dataset.bpPick = String(value);
      button.appendChild(html);
      return button;
    }

    function offer(brand, price) {
      var frag = document.createDocumentFragment();
      var a = document.createElement("span");
      a.className = "p-bp-name";
      a.textContent = brand;
      var b = document.createElement("span");
      b.className = "p-bp-price";
      b.textContent = price;
      frag.appendChild(a);
      frag.appendChild(document.createTextNode(" "));
      frag.appendChild(b);
      return frag;
    }

    function render(moved) {
      var g = play(seq);
      seq = g.kept;
      seqField.value = seq.join(",");
      undo.hidden = seq.length === 0;
      done.hidden = g.end === null;
      round.hidden = g.end !== null;
      offers.textContent = "";  // also when done: no choice of the last round is sent a second time
      if (g.end === null) {
        g.active.forEach(function (code) {
          var brand = cfg.brands[code - 1];
          offers.appendChild(option(code, offer(brand.label, brand.prices[g.steps[code - 1]])));
        });
        if (cfg.none) offers.appendChild(option(0, document.createTextNode(cfg.noneLabel)));
        if (count) count.textContent = countText.replace("{n}", String(seq.length + 1));
        if (moved) offers.querySelector("button").focus();
      } else if (moved) {
        done.tabIndex = -1;
        done.focus();  // the offer that had the focus is gone; else it would fall back to the page
        // pages with "auto_next" go on once the rounds are done
        root.dispatchEvent(new CustomEvent("item:complete", { bubbles: true }));
      }
    }

    offers.addEventListener("click", function (e) {
      var b = e.target.closest("[data-bp-pick]");
      if (!b) return;
      seq.push(parseInt(b.dataset.bpPick, 10));
      render(true);
    });
    undo.addEventListener("click", function () {
      seq.pop();
      render(true);
    });
    render(false);
  });
})();
