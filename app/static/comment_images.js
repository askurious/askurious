// The comments of test runs (editor/comments.html): their images (architecture review 2026-11-29, E9). Loaded only by
// that page after app.js, whose helpers it uses. The code is moved unchanged from app.js.

// Images on comments from test runs (editor/comments.html): a click shows the image over the page, in the dialog of
// the screenshots on the start page (.shot-view); a click anywhere, Esc or × closes it. Without the script the link
// opens the image itself.
(function () {
  var links = document.querySelectorAll("[data-comment-shot]");
  if (!links.length || !window.HTMLDialogElement) return;
  var view = document.createElement("dialog"), from = null;
  view.className = "shot-view";
  view.setAttribute("aria-label", de_en("Bild zum Kommentar", "Image of the comment"));
  view.innerHTML = '<button type="button" class="shot-view-close" aria-label="' + de_en("Schließen", "Close") + '">×</button><img alt=""><p></p>';
  document.body.appendChild(view);
  links.forEach(function (a) {
    a.addEventListener("click", function (e) {
      e.preventDefault();
      from = a;
      view.querySelector("img").src = a.href;
      view.querySelector("img").alt = (a.querySelector("img") || {}).alt || "";
      view.querySelector("p").textContent = a.dataset.caption || "";
      view.showModal();
    });
  });
  view.addEventListener("click", function () { view.close(); });
  view.addEventListener("close", function () { if (from) from.focus(); });
})();
