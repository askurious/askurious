// File upload (items/file_upload.py): the page goes as multipart with the files in it. Here an image is made smaller
// before it goes (longer side at most 2560 pixels, JPEG; the server writes it anew all the same), a file over 8 MB is
// refused at once, and only the rows in use plus one empty one are shown (choosing a file opens the next). Without this script every row stays
// visible and the server does the rest.
(function () {
  var boxes = document.querySelectorAll("[data-files]");
  if (!boxes.length) return;
  var MAX_BYTES = 8 * 1024 * 1024, PAGE_BYTES = 9 * 1024 * 1024, SIDE = 2560;
  var canSwap = !!(window.DataTransfer && window.HTMLCanvasElement && HTMLCanvasElement.prototype.toBlob);

  function pageBytes(form) {
    var sum = 0;
    Array.prototype.forEach.call(form.querySelectorAll("input[type=file]"), function (f) {
      if (f.files) Array.prototype.forEach.call(f.files, function (x) { sum += x.size; });
    });
    return sum;
  }

  function smaller(file, done) {
    // the photo as the browser shows it (turned as the camera said), drawn at most SIDE pixels wide or high
    var url = URL.createObjectURL(file), img = new Image();
    img.onload = function () {
      var w = img.naturalWidth, h = img.naturalHeight, scale = Math.min(1, SIDE / Math.max(w, h));
      var canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(w * scale)); canvas.height = Math.max(1, Math.round(h * scale));
      var ctx = canvas.getContext("2d");
      ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
      URL.revokeObjectURL(url);
      canvas.toBlob(function (blob) {
        if (!blob || blob.size >= file.size && scale === 1 && file.type === "image/jpeg") { done(null); return; }
        done(new File([blob], (file.name || "foto").replace(/\.[^.]*$/, "") + ".jpg", { type: "image/jpeg" }));
      }, "image/jpeg", 0.85);
    };
    img.onerror = function () { URL.revokeObjectURL(url); done(null); };  // a format this browser cannot draw: as it is
    img.src = url;
  }

  boxes.forEach(function (box) {
    var form = box.closest("form");
    if (form) form.enctype = "multipart/form-data";
    var slots = Array.prototype.slice.call(box.querySelectorAll("[data-files-slot]"));

    function used(slot) {
      var input = slot.querySelector("[data-files-input]");
      return slot.hasAttribute("data-files-stored") || (input && input.files && input.files.length);
    }
    function arrange() {
      // every row in use, then one empty row: choosing a file there shows the next
      var empty = false;
      slots.forEach(function (slot) {
        if (used(slot)) { slot.hidden = false; return; }
        slot.hidden = empty;
        empty = true;
      });
    }
    slots.forEach(function (slot) {
      var input = slot.querySelector("[data-files-input]"), problem = slot.querySelector("[data-files-problem]");
      if (!input) return;
      function say(msg) { problem.textContent = msg || ""; problem.hidden = !msg; }
      function refuse(msg) { input.value = ""; say(msg); arrange(); }
      function check() {
        if (form && pageBytes(form) > PAGE_BYTES) {
          refuse(uiT("Zusammen sind die Dateien dieser Seite zu groß. Bitte wählen Sie weniger oder kleinere Dateien.", "Together the files of this page are too large. Please choose fewer or smaller files."));
          return;
        }
        arrange();
      }
      input.addEventListener("change", function () {
        say("");
        var file = input.files && input.files[0];
        if (!file) { arrange(); return; }
        var image = /^image\//.test(file.type) && file.type !== "image/gif";
        if (image && canSwap) {
          smaller(file, function (small) {
            if (small) {
              var dt = new DataTransfer();
              dt.items.add(small);
              input.files = dt.files;
            }
            if (input.files[0].size > MAX_BYTES) refuse(uiT("Die Datei ist zu groß (höchstens 8 MB).", "The file is too large (at most 8 MB)."));
            else check();
          });
          return;
        }
        if (file.size > MAX_BYTES) { refuse(uiT("Die Datei ist zu groß (höchstens 8 MB).", "The file is too large (at most 8 MB).")); return; }
        check();
      });
    });
    arrange();
  });
})();
