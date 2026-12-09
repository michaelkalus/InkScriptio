// Multi-file upload queue, shared by the dashboard, the upload form and the
// files page. Sends the files one after another to an existing upload view;
// every request carries one file plus the settings the form had when the
// batch started. The views answer JSON to requests marked X-Upload-Batch.
// Markup and texts: templates/core/partials/upload_queue.html.
(function () {
  "use strict";

  var root = document.getElementById("upload-queue");
  if (!root) return;

  var heading = root.querySelector("[data-queue-heading]");
  var list = root.querySelector("[data-queue-list]");
  var message = root.querySelector("[data-queue-message]");
  var continueBtn = root.querySelector("[data-queue-continue]");
  var retryAllBtn = root.querySelector("[data-queue-retry-all]");
  var maxFiles = parseInt(root.getAttribute("data-max-files"), 10) || 10;
  // 0 = no size check here (the server and the proxy still have theirs).
  var maxBytes = parseInt(root.getAttribute("data-max-bytes"), 10) || 0;
  var noticeAt = 0;

  function text(key, vars) {
    var value = root.getAttribute("data-i18n-" + key) || "";
    Object.keys(vars || {}).forEach(function (name) {
      value = value.split("{" + name + "}").join(String(vars[name]));
    });
    return value;
  }

  // ASCII-only number formatting, no locale words.
  function mb(bytes) { return (bytes / (1024 * 1024)).toFixed(1) + " MB"; }

  function randomKey() {
    if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID();
    return Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 14);
  }

  function showMessage(value) {
    message.textContent = value || "";
    message.hidden = !value;
  }

  // Files of a drop without folders (a folder cannot be read as a file and
  // would only fail as a network error). Says so when something was left out.
  function filesFromDrop(dataTransfer) {
    var files = Array.prototype.slice.call((dataTransfer && dataTransfer.files) || []);
    var entries = Array.prototype.slice.call((dataTransfer && dataTransfer.items) || []);
    var folders = 0;
    if (entries.length && typeof entries[0].webkitGetAsEntry === "function") {
      files = [];
      entries.forEach(function (entry) {
        if (entry.kind !== "file") return;
        var fsEntry = entry.webkitGetAsEntry();
        if (fsEntry && fsEntry.isDirectory) { folders += 1; return; }
        var file = entry.getAsFile();
        if (file) files.push(file);
      });
    }
    if (folders) {
      root.hidden = false;
      showMessage(text("folders"));
      noticeAt = Date.now();
    }
    return files;
  }

  // A FileList for <input type="file">.files from an array of files.
  function toFileList(files) {
    var transfer = new DataTransfer();
    files.forEach(function (file) { transfer.items.add(file); });
    return transfer.files;
  }

  function el(tag, className, content) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (content !== undefined) node.textContent = content;
    return node;
  }

  function create(options) {
    var form = options.form;
    var items = [];
    var fields = [];
    var running = false;

    function warnBeforeLeaving(evt) {
      evt.preventDefault();
      evt.returnValue = "";
    }

    function setRunning(value) {
      running = value;
      if (value) window.addEventListener("beforeunload", warnBeforeLeaving);
      else window.removeEventListener("beforeunload", warnBeforeLeaving);
      // Retry buttons wait until the queue is idle again.
      Array.prototype.forEach.call(list.querySelectorAll("button"), function (button) { button.disabled = value; });
      if (value) retryAllBtn.hidden = true;
      if (options.onBusy) options.onBusy(value);
    }

    function leave() {
      window.removeEventListener("beforeunload", warnBeforeLeaving);
      window.location.assign(options.afterUrl);
    }

    // Row: name on the left, state on the right, a thin bar while uploading.
    function buildRow(item) {
      var row = el("li", "py-2.5");
      var line = el("div", "flex items-baseline justify-between gap-4 text-sm");
      item.nameBox = el("span", "min-w-0 truncate text-stone-900", item.file.name);
      item.stateBox = el("span", "shrink-0 font-mono text-xs text-stone-500");
      line.appendChild(item.nameBox);
      line.appendChild(item.stateBox);
      item.track = el("div", "mt-1.5 h-1.5 overflow-hidden rounded-full bg-ink-100");
      item.bar = el("div", "h-full rounded-full bg-ink-600");
      item.bar.style.width = "0%";
      item.track.appendChild(item.bar);
      item.track.hidden = true;
      item.detail = el("div", "mt-1 flex flex-wrap items-center justify-between gap-3 text-sm text-red-700");
      item.detail.hidden = true;
      row.appendChild(line);
      row.appendChild(item.track);
      row.appendChild(item.detail);
      item.row = row;
      render(item);
      return row;
    }

    function render(item) {
      item.track.hidden = item.state !== "uploading";
      item.detail.hidden = item.state !== "failed";
      item.stateBox.className = "shrink-0 font-mono text-xs " +
        (item.state === "failed" ? "text-red-700" : item.state === "done" ? "text-ink-700" : "text-stone-500");
      if (item.state === "waiting") item.stateBox.textContent = text("waiting");
      if (item.state === "uploading") item.stateBox.textContent = text("uploading");
      if (item.state === "done") item.stateBox.textContent = "✓ " + text("done");
      if (item.state === "failed") {
        item.stateBox.textContent = "✕";
        item.detail.textContent = "";
        item.detail.appendChild(el("span", "min-w-0", item.error));
        if (item.retryable) {
          var retry = el("button",
            "shrink-0 rounded-md bg-white px-2.5 py-1 text-xs font-medium text-stone-700 ring-1 ring-inset ring-stone-300 hover:bg-stone-50 disabled:cursor-not-allowed disabled:opacity-50",
            text("retry"));
          retry.type = "button";
          retry.disabled = running;
          retry.addEventListener("click", function () {
            if (running || item.state !== "failed") return;
            item.state = "waiting";
            render(item);
            run();
          });
          item.detail.appendChild(retry);
        }
      }
    }

    function fail(item, error, retryable) {
      item.state = "failed";
      item.error = error;
      item.retryable = retryable;
      render(item);
    }

    function succeed(item, body) {
      item.state = "done";
      // The link comes from the server (reverse()); only same-site paths are used.
      if (typeof body.detail_url === "string" && body.detail_url.charAt(0) === "/" && body.detail_url.charAt(1) !== "/") {
        var link = el("a", "min-w-0 truncate font-medium text-ink-700 underline underline-offset-2 hover:text-ink-900", item.file.name);
        link.href = body.detail_url;
        item.row.firstChild.replaceChild(link, item.nameBox);
        item.nameBox = link;
      }
      render(item);
    }

    // An answer that will be the same for every other file: do not send them.
    function failWaiting(error, retryable) {
      items.forEach(function (other) {
        if (other.state === "waiting") fail(other, error, retryable);
      });
    }

    function count(state) {
      return items.filter(function (item) { return item.state === state; }).length;
    }

    function send(item, position) {
      var data = new FormData();
      fields.forEach(function (pair) { data.append(pair[0], pair[1]); });
      data.append("file", item.file, item.file.name);

      var xhr = new XMLHttpRequest();
      var startedAt = Date.now();
      var settled = false;

      item.state = "uploading";
      item.bar.style.width = "0%";
      render(item);
      heading.textContent = text("heading", { current: position + 1, total: items.length });

      function settle(apply) {
        if (settled) return;
        settled = true;
        apply();
        next();
      }

      xhr.upload.addEventListener("progress", function (e) {
        if (settled || !e.lengthComputable || !e.total) return;
        var percent = Math.round((e.loaded / e.total) * 100);
        item.bar.style.width = percent + "%";
        if (percent >= 100) {
          item.stateBox.textContent = text("processing");
          return;
        }
        var elapsed = (Date.now() - startedAt) / 1000;
        var speed = elapsed > 0.3 ? " · " + mb(e.loaded / elapsed) + "/s" : "";
        item.stateBox.textContent = percent + "%" + speed;
      });

      xhr.addEventListener("load", function () {
        var body = null;
        try { body = JSON.parse(xhr.responseText); } catch (err) { body = null; }
        if (!body || typeof body !== "object") body = null;

        settle(function () {
          if (xhr.status === 429) {
            // Hourly limit: nothing more is sent, the rest can be retried later.
            fail(item, text("rate-limited"), true);
            failWaiting(text("rate-limited"), true);
          } else if (xhr.status === 413) {
            fail(item, text("too-large"), false);
          } else if (xhr.status === 200 && body && body.ok === true) {
            succeed(item, body);
          } else if (body && body.ok === false && typeof body.error === "string" && body.error) {
            if (body.code === "invalid_file") {
              // This file only; a retry cannot help.
              fail(item, body.error, false);
            } else if (body.code === "in_progress") {
              fail(item, body.error, true);
            } else if (body.code === "unavailable") {
              // The server could not queue the job; the same awaits the other files.
              fail(item, body.error, true);
              failWaiting(body.error, true);
            } else {
              // Wrong settings (model, language...): the same for every file, and a
              // retry would send the same settings again.
              fail(item, body.error, false);
              failWaiting(body.error, false);
            }
          } else if (xhr.status === 200 || xhr.status === 401 || xhr.status === 403) {
            // The login page instead of JSON, or a refused session/CSRF token:
            // signed out. Nothing else can get through until the page is reloaded.
            fail(item, text("failed"), false);
            failWaiting(text("failed"), false);
            showMessage(text("signed-out"));
          } else {
            // A server error or an unreadable answer.
            fail(item, text("failed"), true);
          }
        });
      });

      ["error", "abort", "timeout"].forEach(function (type) {
        xhr.addEventListener(type, function () {
          settle(function () { fail(item, text("failed"), true); });
        });
      });

      xhr.open("POST", options.url);
      xhr.setRequestHeader("X-Upload-Batch", "1");
      xhr.setRequestHeader("X-Upload-Key", item.key);
      xhr.setRequestHeader("X-Requested-With", "XMLHttpRequest");
      xhr.setRequestHeader("Accept", "application/json");
      xhr.send(data);
    }

    function next() {
      for (var i = 0; i < items.length; i++) {
        if (items[i].state === "waiting") {
          send(items[i], i);
          return;
        }
      }
      finish();
    }

    function finish() {
      var done = count("done");
      heading.textContent = text("finished", { done: done, total: items.length });
      if (done === items.length) {
        // Keep the page locked until the next one loads.
        leave();
        return;
      }
      setRunning(false);
      continueBtn.hidden = done === 0;
      retryAllBtn.hidden = retryable().length < 2;
    }

    function retryable() {
      return items.filter(function (item) { return item.state === "failed" && item.retryable; });
    }

    function run() {
      continueBtn.hidden = true;
      setRunning(true);
      // The form is locked now: keep keyboard and screen reader users at the progress.
      heading.focus({ preventScroll: true });
      next();
    }

    retryAllBtn.textContent = text("retry-all");
    retryAllBtn.addEventListener("click", function () {
      if (running) return;
      var again = retryable();
      if (!again.length) return;
      again.forEach(function (item) {
        item.state = "waiting";
        render(item);
      });
      run();
    });

    continueBtn.addEventListener("click", function () {
      if (!running) leave();
    });

    return {
      // Returns false when nothing was started (busy, no files, too many files).
      start: function (files) {
        var picked = Array.prototype.slice.call(files || []);
        if (running || !picked.length) return false;

        root.hidden = false;
        if (picked.length > maxFiles) {
          // Rows of an earlier batch (failed files waiting for a retry) stay.
          showMessage(text("too-many", { max: maxFiles }));
          return false;
        }
        // A notice from the drop that started this batch (folders left out) stays.
        if (Date.now() - noticeAt > 1000) showMessage("");
        list.textContent = "";
        heading.textContent = "";
        continueBtn.hidden = true;
        retryAllBtn.hidden = true;

        // Settings are read once: every file and every retry gets the same ones.
        fields = [];
        new FormData(form).forEach(function (value, name) {
          if (name === "file" || name === "url" || typeof value !== "string") return;
          fields.push([name, value]);
        });

        items = picked.map(function (file) {
          var item = { file: file, state: "waiting", retryable: false, error: "", key: randomKey() };
          if (maxBytes && file.size > maxBytes) {
            // Refused by the proxy anyway, after the whole file went over the wire.
            item.state = "failed";
            item.error = text("too-large");
          }
          list.appendChild(buildRow(item));
          return item;
        });
        run();
        return true;
      },
      busy: function () { return running; },
      // Busy, or showing failed rows the user has not dealt with yet.
      active: function () { return running || count("failed") > 0; }
    };
  }

  window.UploadQueue = { create: create, text: text, filesFromDrop: filesFromDrop, toFileList: toFileList };
})();
