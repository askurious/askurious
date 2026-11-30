// Landing page carousel: arrows, dots and arrow keys; the track itself scrolls natively (swipe, trackpad)
(function () {
  document.querySelectorAll("[data-carousel]").forEach(function (box) {
    var track = box.querySelector(".shots-track");
    var slides = box.querySelectorAll(".shot");
    var dots = box.querySelectorAll("[data-dot]");
    var prev = box.querySelector("[data-prev]"), next = box.querySelector("[data-next]");
    function current() { return Math.round(track.scrollLeft / Math.max(1, slides[0].offsetWidth + 16)); }
    function go(i) { i = Math.max(0, Math.min(slides.length - 1, i)); track.scrollTo({ left: slides[i].offsetLeft - track.offsetLeft }); }
    function update() {
      var i = current();
      dots.forEach(function (d, k) { d.setAttribute("aria-current", k === i ? "true" : "false"); });
      prev.disabled = i === 0; next.disabled = i === slides.length - 1;
    }
    prev.addEventListener("click", function () { go(current() - 1); });
    next.addEventListener("click", function () { go(current() + 1); });
    dots.forEach(function (d) { d.addEventListener("click", function () { go(+d.dataset.dot); }); });
    track.addEventListener("keydown", function (e) {
      if (e.key === "ArrowRight") { e.preventDefault(); go(current() + 1); }
      if (e.key === "ArrowLeft") { e.preventDefault(); go(current() - 1); }
    });
    var t = null;
    track.addEventListener("scroll", function () { clearTimeout(t); t = setTimeout(update, 60); });
    window.addEventListener("resize", update);
    update();
    // data-autoplay (landing head): the next screenshot every few seconds, round; it rests while the pointer or the
    // focus is on it and stops for good once someone steers it; never with reduced motion
    if (box.hasAttribute("data-autoplay") && !(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches)) {
      var resting = false, timer = setInterval(function () {
        if (!resting && !document.hidden) go(current() + 1 < slides.length ? current() + 1 : 0);
      }, 6000);
      box.addEventListener("mouseenter", function () { resting = true; });
      box.addEventListener("mouseleave", function () { resting = false; });
      box.addEventListener("focusin", function () { resting = true; });
      box.addEventListener("focusout", function () { resting = false; });
      [prev, next].concat(Array.prototype.slice.call(dots)).forEach(function (b) {
        b.addEventListener("click", function () { clearInterval(timer); });
      });
      track.addEventListener("touchstart", function () { clearInterval(timer); }, { passive: true });
    }
    // a click on a screenshot shows it over the page (a dialog); a click anywhere, Esc or × closes it, the arrow
    // keys page through the screenshots. Without the script the link opens the image itself.
    var links = box.querySelectorAll(".shot a");
    if (!links.length || !window.HTMLDialogElement) return;
    var view = document.createElement("dialog");
    view.className = "shot-view";
    view.setAttribute("aria-label", de_en("Screenshot groß", "Large screenshot"));
    view.innerHTML = '<button type="button" class="shot-view-close" aria-label="' + de_en("Schließen", "Close") + '">×</button><img alt=""><p></p>' +
      '<button type="button" class="shot-view-nav shot-view-prev" data-view-prev aria-label="' + de_en("Vorheriger Screenshot", "Previous screenshot") + '"><span aria-hidden="true">‹</span></button>' +
      '<button type="button" class="shot-view-nav shot-view-next" data-view-next aria-label="' + de_en("Nächster Screenshot", "Next screenshot") + '"><span aria-hidden="true">›</span></button>';
    document.body.appendChild(view);
    var big = view.querySelector("img"), caption = view.querySelector("p"), at = 0;
    function show(i) {
      at = (i + links.length) % links.length;
      var small = links[at].querySelector("img"), fig = links[at].closest("figure").querySelector("figcaption");
      big.src = links[at].href;
      big.alt = small ? small.alt : "";
      // the caption and the credit line (a span) are separate parts: a space between them, not "markierenKarte:"
      caption.textContent = fig ? Array.prototype.map.call(fig.childNodes, function (n) { return n.textContent.trim(); })
        .filter(Boolean).join(" ") : "";
    }
    links.forEach(function (a, i) {
      a.addEventListener("click", function (e) {
        e.preventDefault();
        show(i);
        view.showModal();
        box.dispatchEvent(new Event("mouseenter"));  // the carousel rests meanwhile
      });
    });
    // the outer fifths of the screen page through the screenshots (the arrows); a click on the middle three fifths,
    // like a click anywhere else, closes the view
    view.querySelector("[data-view-prev]").addEventListener("click", function (e) { e.stopPropagation(); show(at - 1); });
    view.querySelector("[data-view-next]").addEventListener("click", function (e) { e.stopPropagation(); show(at + 1); });
    view.addEventListener("click", function () { view.close(); });
    view.addEventListener("close", function () { box.dispatchEvent(new Event("mouseleave")); links[at].focus(); go(at); });
    view.addEventListener("keydown", function (e) {
      if (e.key === "ArrowRight") { e.preventDefault(); show(at + 1); }
      if (e.key === "ArrowLeft") { e.preventDefault(); show(at - 1); }
    });
  });
})();
