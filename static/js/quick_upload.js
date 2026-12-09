// Dashboard quick upload: drop or pick a file (or paste a link) and submit it
// with the user's validated defaults. The form posts via htmx to core:upload;
// success answers with HX-Redirect, errors swap into #upload-error-container.
// Several files at once go through the shared queue (upload_queue.js) instead.
(function () {
  "use strict";

  var form = document.querySelector("[data-quick-upload]");
  if (!form) return;

  var i18n = JSON.parse(document.getElementById("quick-upload-i18n").textContent);
  var fileInput = form.querySelector('input[type="file"]');
  var dropZone = document.querySelector("[data-drop-zone]");
  var progress = document.getElementById("quick-upload-progress");
  var bar = document.getElementById("quick-upload-bar");
  var label = document.getElementById("quick-upload-label");
  var detail = document.getElementById("quick-upload-detail");
  var errorBox = document.getElementById("upload-error-container");
  var uploading = false;
  var startedAt = 0;

  // Several files: the queue sends them one by one with the same hidden defaults.
  var queue = window.UploadQueue ? window.UploadQueue.create({
    form: form,
    url: form.getAttribute("data-upload-url"),
    afterUrl: form.getAttribute("data-after-url"),
    onBusy: function (busy) {
      form.inert = busy;
      form.setAttribute("aria-busy", busy ? "true" : "false");
      // Idle with failed rows left: the page stays, so show the new jobs in place.
      if (!busy) refreshProcessing();
    }
  }) : null;

  // Reload only the "In progress" panel (the page itself must keep the queue rows).
  function refreshProcessing() {
    var url = form.getAttribute("data-processing-url");
    if (!url || !window.htmx || !document.getElementById("dashboard-processing")) return;
    window.htmx.ajax("GET", url, { target: "#dashboard-processing", swap: "outerHTML" });
  }

  function queueBusy() { return !!queue && queue.busy(); }

  // More than one file -> queue. Returns true when the queue took the files.
  function handOver(files) {
    if (!queue || files.length < 2) return false;
    if (errorBox) errorBox.innerHTML = "";
    queue.start(files);
    return true;
  }

  // ASCII-only number formatting, no locale words.
  function mb(bytes) { return (bytes / (1024 * 1024)).toFixed(1) + " MB"; }
  function eta(seconds) {
    if (!isFinite(seconds) || seconds < 0) return "";
    seconds = Math.round(seconds);
    var s = seconds % 60;
    return "~" + Math.floor(seconds / 60) + ":" + (s < 10 ? "0" + s : s);
  }

  function setBusy(busy) {
    uploading = busy;
    form.setAttribute("aria-busy", busy ? "true" : "false");
    // Only buttons: the file/URL inputs carry the payload and their disabled
    // state encodes which one of the two is active.
    form.querySelectorAll("button").forEach(function (el) { el.disabled = busy; });
    if (progress) progress.hidden = !busy;
  }

  function start(isFile) {
    if (errorBox) errorBox.innerHTML = "";
    if (bar) { bar.style.width = "100%"; bar.classList.add("progress-indeterminate"); }
    if (label) label.textContent = isFile ? i18n.uploading : i18n.downloading;
    if (detail) detail.textContent = "";
    setBusy(true);
  }

  function submit() {
    if (uploading) return;
    // Validate before htmx: an empty URL or no file must not post.
    if (!form.reportValidity()) return;
    var isFile = fileInput && !fileInput.disabled && fileInput.files.length > 0;
    start(isFile);
    if (window.htmx) window.htmx.trigger(form, "quick-upload");
  }

  if (fileInput) {
    fileInput.addEventListener("change", function () {
      if (uploading || queueBusy()) return;
      if (fileInput.files.length > 1) {
        // Copy first: clearing the input empties its live FileList.
        var picked = Array.prototype.slice.call(fileInput.files);
        fileInput.value = "";
        handOver(picked);
        return;
      }
      if (fileInput.files.length) submit();
    });
  }

  form.addEventListener("submit", function (evt) {
    evt.preventDefault();
    submit();
  });

  if (dropZone && fileInput) {
    ["dragenter", "dragover"].forEach(function (type) {
      dropZone.addEventListener(type, function (evt) {
        evt.preventDefault();
        dropZone.dataset.dragging = "true";
      });
    });
    ["dragleave", "drop"].forEach(function (type) {
      dropZone.addEventListener(type, function (evt) {
        evt.preventDefault();
        delete dropZone.dataset.dragging;
      });
    });
    dropZone.addEventListener("drop", function (evt) {
      if (uploading || queueBusy() || fileInput.disabled) return;
      // Folders are left out (with a notice); what remains are real files.
      var files = window.UploadQueue ? window.UploadQueue.filesFromDrop(evt.dataTransfer)
        : Array.prototype.slice.call((evt.dataTransfer && evt.dataTransfer.files) || []);
      if (!files.length) return;
      if (handOver(files)) return;
      fileInput.files = window.UploadQueue ? window.UploadQueue.toFileList(files) : evt.dataTransfer.files;
      submit();
    });
  }

  // Real byte progress: hook xhr.upload (htmx progress events track the response).
  document.body.addEventListener("htmx:beforeSend", function (evt) {
    if (evt.detail.elt !== form) return;
    var xhr = evt.detail.xhr;
    startedAt = Date.now();
    if (!xhr || !xhr.upload) return;
    xhr.upload.addEventListener("progress", function (e) {
      if (!e.lengthComputable || !e.total) return;
      var percent = Math.round((e.loaded / e.total) * 100);
      bar.classList.remove("progress-indeterminate");
      bar.style.width = percent + "%";
      var elapsed = (Date.now() - startedAt) / 1000;
      var extra = "";
      if (elapsed > 0.3) {
        var speed = e.loaded / elapsed;
        extra = " · " + mb(speed) + "/s · " + eta((e.total - e.loaded) / speed);
      }
      detail.textContent = percent + "% · " + mb(e.loaded) + " / " + mb(e.total) + extra;
      if (percent >= 100) {
        label.textContent = i18n.processing;
        detail.textContent = "";
      }
    });
  });

  // The "In progress" poll asks for a page refresh when its jobs drain. Not while
  // the queue is sending or still shows failed files: a reload would lose them.
  document.body.addEventListener("htmx:beforeOnLoad", function (evt) {
    var xhr = evt.detail && evt.detail.xhr;
    if (!queue || !queue.active() || !xhr || !xhr.getResponseHeader("HX-Refresh")) return;
    evt.preventDefault();
    // The jobs drained: show the empty panel instead of asking again every few seconds.
    if (!queue.busy()) refreshProcessing();
  });

  // Validation error from the server: the error partial was swapped in.
  document.body.addEventListener("htmx:afterSwap", function (evt) {
    if (evt.detail.target === errorBox) setBusy(false);
  });

  function failed() {
    if (!uploading) return;
    setBusy(false);
    if (window.showToast) window.showToast("error", i18n.failed);
  }
  document.body.addEventListener("htmx:sendError", failed);
  document.body.addEventListener("htmx:responseError", failed);
})();
