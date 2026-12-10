// Transcription detail page. Data comes from the #detail-config JSON blob
// (URLs, flags, translated strings); no inline handlers (CSP).
(function () {
  "use strict";

  var config = JSON.parse(document.getElementById("detail-config").textContent);
  var i18n = config.i18n;
  var urls = config.urls;

  function $(id) { return document.getElementById(id); }
  function csrf() {
    var el = document.querySelector("[name=csrfmiddlewaretoken]");
    return el ? el.value : "";
  }
  function toast(kind, text) { if (window.showToast) window.showToast(kind, text); }
  function post(url, body, extraHeaders) {
    var headers = { "X-CSRFToken": csrf() };
    Object.keys(extraHeaders || {}).forEach(function (k) { headers[k] = extraHeaders[k]; });
    return fetch(url, { method: "POST", body: body, headers: headers });
  }
  // The server answers a saved edit with the new revision number. The page as
  // a whole is current only when nobody else saved in between (number + 1).
  // (No header: the save changed nothing.) The title is tracked on its own, it
  // only ever collides with another title change.
  var titleRevision = config.revision;
  function noteRevision(response, fallback) {
    var value = parseInt(response.headers.get("X-Transcription-Revision"), 10);
    if (isNaN(value)) return fallback;
    if (value === config.revision + 1) {
      config.revision = value;
      var hidden = $("fulltext-revision");
      if (hidden) hidden.value = config.revision;
    }
    return String(value);
  }
  var fullTextForm = $("fulltext-form");
  if (fullTextForm) {
    fullTextForm.addEventListener("htmx:responseError", function (e) {
      var xhr = e.detail.xhr;
      if (xhr && xhr.status === 409) toast("error", xhr.responseText);
    });
  }

  function isTyping(el) {
    if (!el) return false;
    var tag = el.tagName;
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
  }
  function formatTime(seconds) {
    if (isNaN(seconds) || seconds < 0) return "0:00";
    var total = Math.floor(seconds);
    var h = Math.floor(total / 3600);
    var m = Math.floor((total % 3600) / 60);
    var s = total % 60;
    var ss = (s < 10 ? "0" : "") + s;
    if (h) return h + ":" + (m < 10 ? "0" : "") + m + ":" + ss;
    return m + ":" + ss;
  }

  // AI disclosure notices (AI Act art. 50) prepended to copied text; '' = disabled
  function withAiDisclosure(kind, text) {
    var notice = config.aiDisclosure[kind];
    return notice ? notice + "\n\n" + text : text;
  }

  // ---------------------------------------------------------------------------
  // Title
  // ---------------------------------------------------------------------------
  var titleView = $("title-view");
  var titleForm = $("title-form");
  var titleEditBtn = $("title-edit-btn");
  if (titleForm && titleEditBtn) {
    var titleInput = $("title-input");
    var titleText = $("title-text");
    var showTitleForm = function (show) {
      titleView.hidden = show;
      titleForm.hidden = !show;
      if (show) { titleInput.focus(); titleInput.select(); } else { titleEditBtn.focus(); }
    };
    titleEditBtn.addEventListener("click", function () { showTitleForm(true); });
    $("title-cancel").addEventListener("click", function () { showTitleForm(false); });
    titleInput.addEventListener("keydown", function (e) {
      if (e.key === "Escape") showTitleForm(false);
    });
    titleForm.addEventListener("submit", function (e) {
      e.preventDefault();
      var value = titleInput.value.trim();
      var body = new URLSearchParams();
      body.append("title", value);
      body.append("revision", titleRevision);
      post(urls.save, body).then(function (r) {
        if (r.status === 409) { r.text().then(function (t) { toast("error", t); }); return; }
        if (!r.ok) { toast("error", i18n.saveFailed); return; }
        titleRevision = parseInt(noteRevision(r, String(titleRevision)), 10);
        var shown = value || config.fallbackTitle;
        titleText.textContent = shown;
        document.title = shown + " - InkScriptio";
        showTitleForm(false);
        toast("success", i18n.titleUpdated);
      }).catch(function () { toast("error", i18n.saveFailed); });
    });
  }

  // ---------------------------------------------------------------------------
  // Confirmations
  // ---------------------------------------------------------------------------
  var cancelBtn = $("cancel-btn");
  if (cancelBtn) {
    cancelBtn.addEventListener("click", function (e) {
      if (!confirm(i18n.confirmCancel)) e.preventDefault();
    });
  }
  var deleteMediaBtn = $("delete-media-btn");
  if (deleteMediaBtn) {
    deleteMediaBtn.addEventListener("click", function (e) {
      var msg = config.hasSiblings
        ? i18n.confirmDeleteMediaSiblings + "\n\n" + i18n.confirmDeleteMediaContinue
        : i18n.confirmDeleteMedia;
      if (!confirm(msg)) e.preventDefault();
    });
  }

  // ---------------------------------------------------------------------------
  // Tabs (WAI-ARIA tabs: arrow keys, Home/End)
  // ---------------------------------------------------------------------------
  var tabs = Array.prototype.slice.call(document.querySelectorAll('[role="tab"][data-tab]'));
  var searchBar = $("segment-search-bar");

  function switchTab(name, focus) {
    var found = false;
    tabs.forEach(function (tab) {
      var active = tab.dataset.tab === name;
      if (active) found = true;
      tab.setAttribute("aria-selected", active ? "true" : "false");
      tab.tabIndex = active ? 0 : -1;
      tab.classList.toggle("border-ink-600", active);
      tab.classList.toggle("text-ink-700", active);
      tab.classList.toggle("font-medium", active);
      tab.classList.toggle("border-transparent", !active);
      tab.classList.toggle("text-stone-600", !active);
      var panel = $(tab.getAttribute("aria-controls"));
      if (panel) panel.hidden = !active;
      if (active && focus) tab.focus();
    });
    if (searchBar) searchBar.classList.toggle("invisible", name !== "segments");
    return found;
  }

  tabs.forEach(function (tab, i) {
    tab.addEventListener("click", function () { switchTab(tab.dataset.tab); });
    tab.addEventListener("keydown", function (e) {
      var next = null;
      if (e.key === "ArrowRight") next = tabs[(i + 1) % tabs.length];
      else if (e.key === "ArrowLeft") next = tabs[(i - 1 + tabs.length) % tabs.length];
      else if (e.key === "Home") next = tabs[0];
      else if (e.key === "End") next = tabs[tabs.length - 1];
      if (next) { e.preventDefault(); switchTab(next.dataset.tab, true); }
    });
  });

  document.addEventListener("click", function (e) {
    var opener = e.target.closest("[data-open-tab]");
    if (!opener) return;
    if (switchTab(opener.dataset.openTab, true)) {
      $("tab-" + opener.dataset.openTab).scrollIntoView({ behavior: "smooth", block: "start" });
    }
  });

  // #summary opens the summary tab, or scrolls to the panel that creates one.
  if (window.location.hash) {
    var wanted = window.location.hash.substring(1);
    if (!switchTab(wanted) && wanted === "summary" && $("summary-panel")) {
      $("summary-panel").scrollIntoView({ block: "start" });
    }
  }

  // ---------------------------------------------------------------------------
  // Copy
  // ---------------------------------------------------------------------------
  function copyText(kind, text, message) {
    navigator.clipboard.writeText(withAiDisclosure(kind, text)).then(function () {
      toast("success", message);
    });
  }
  document.addEventListener("click", function (e) {
    if (e.target.closest("[data-copy-transcript]")) {
      var text = $("transcription-text");
      if (text) copyText("transcription", text.textContent, i18n.copiedToClipboard);
      return;
    }
    var copySummaryBtn = e.target.closest("[data-copy-summary]");
    if (copySummaryBtn) {
      var el = $("summary-" + copySummaryBtn.dataset.copySummary);
      if (el) copyText("summary", el.textContent, i18n.summaryCopied);
      return;
    }
    var deleteSummaryBtn = e.target.closest("[data-delete-summary]");
    if (deleteSummaryBtn) deleteSummary(deleteSummaryBtn.dataset.deleteSummary);
  });

  // ---------------------------------------------------------------------------
  // Player: WaveSurfer for audio, the <video> element for video
  // ---------------------------------------------------------------------------
  var video = $("media-player");
  var waveformEl = $("waveform");
  var playBtn = $("player-play");
  var timeEl = $("player-time");
  var speedEl = $("player-speed");
  var volumeEl = $("player-volume");
  var seekEl = $("player-seek");
  var wavesurfer = null;

  function setPlaying(playing) {
    if (!playBtn) return;
    $("icon-play").classList.toggle("hidden", playing);
    $("icon-pause").classList.toggle("hidden", !playing);
    playBtn.setAttribute("aria-label", playing ? i18n.pause : i18n.play);
  }
  function showTime(current, duration) {
    if (!timeEl) return;
    timeEl.innerHTML = "";
    timeEl.appendChild(document.createTextNode(formatTime(current) + " "));
    var total = document.createElement("span");
    total.className = "text-stone-500";
    total.textContent = "/ " + formatTime(duration);
    timeEl.appendChild(total);
  }

  // The tab and search row sticks right under the pinned player bar (CSS --player-h).
  var playerBar = $("player-bar");
  function syncPlayerHeight() {
    document.documentElement.style.setProperty("--player-h", (playerBar ? playerBar.offsetHeight : 0) + "px");
  }
  syncPlayerHeight();
  window.addEventListener("resize", syncPlayerHeight);

  var player = {
    ready: false,
    playPause: function () {
      if (wavesurfer) wavesurfer.playPause();
      else if (video) { if (video.paused) video.play(); else video.pause(); }
    },
    seek: function (seconds, play) {
      if (wavesurfer) { wavesurfer.setTime(Math.max(0, seconds)); if (play) wavesurfer.play(); }
      else if (video) { video.currentTime = Math.max(0, seconds); if (play) video.play(); }
    },
    current: function () {
      if (wavesurfer) return wavesurfer.getCurrentTime();
      return video ? video.currentTime : 0;
    },
    duration: function () {
      if (wavesurfer) return wavesurfer.getDuration();
      return video ? video.duration : 0;
    },
    setRate: function (rate) {
      if (wavesurfer) wavesurfer.setPlaybackRate(rate, true);
      else if (video) video.playbackRate = rate;
    },
    setVolume: function (v) {
      if (wavesurfer) wavesurfer.setVolume(v);
      else if (video) video.volume = v;
    },
  };

  function onTime(current) {
    showTime(current, player.duration());
    highlightSegment(current);
    if (seekEl && player.duration()) seekEl.value = Math.round((current / player.duration()) * 1000);
  }

  function renderFlagMarkers(duration) {
    var markers = $("waveform-markers");
    if (!markers || !duration || !config.flagged.length) return;
    markers.innerHTML = "";
    config.flagged.forEach(function (seg) {
      var marker = document.createElement("button");
      marker.type = "button";
      marker.className = "pointer-events-auto absolute top-0 bottom-0 w-1 -ml-0.5 bg-amber-500/80 hover:bg-amber-600";
      marker.style.left = (seg.start / duration) * 100 + "%";
      marker.title = seg.text;
      marker.setAttribute("aria-label", formatTime(seg.start) + " " + seg.text);
      marker.addEventListener("click", function () { player.seek(seg.start, false); });
      markers.appendChild(marker);
    });
  }

  function playerReady() {
    player.ready = true;
    if (playBtn) playBtn.disabled = false;
    showTime(0, player.duration());
    if (speedEl) player.setRate(parseFloat(speedEl.value));
    if (volumeEl) player.setVolume(parseFloat(volumeEl.value));
  }

  if (waveformEl && window.WaveSurfer && urls.media) {
    var wsOptions = function (extra) {
      var o = {
        container: "#waveform",
        waveColor: "#b7cddd",
        progressColor: "#093c5b",
        cursorColor: "#2a6489",
        height: 48,
        normalize: true,
        barWidth: 2,
        barGap: 1,
        barRadius: 2,
      };
      Object.keys(extra).forEach(function (k) { o[k] = extra[k]; });
      return o;
    };
    var bindWavesurfer = function () {
      wavesurfer.on("ready", function () {
        $("waveform-loading").classList.add("hidden");
        playerReady();
        renderFlagMarkers(wavesurfer.getDuration());
      });
      wavesurfer.on("timeupdate", onTime);
      wavesurfer.on("play", function () { setPlaying(true); });
      wavesurfer.on("pause", function () { setPlaying(false); });
    };
    wavesurfer = window.WaveSurfer.create(wsOptions({ url: urls.media }));
    // Formats Web Audio cannot decode (e.g. WebM/Opus): play through an <audio> element.
    wavesurfer.once("error", function (err) {
      console.warn("WaveSurfer decode failed, falling back to media element:", err);
      wavesurfer.destroy();
      var audio = document.createElement("audio");
      audio.src = urls.media;
      audio.crossOrigin = "anonymous";
      wavesurfer = window.WaveSurfer.create(wsOptions({ media: audio }));
      bindWavesurfer();
    });
    bindWavesurfer();
  } else if (video) {
    if (video.readyState >= 1) playerReady();
    else video.addEventListener("loadedmetadata", playerReady);
    video.addEventListener("timeupdate", function () { onTime(video.currentTime); });
    video.addEventListener("play", function () { setPlaying(true); });
    video.addEventListener("pause", function () { setPlaying(false); });
    if (seekEl) {
      seekEl.addEventListener("input", function () {
        if (video.duration) video.currentTime = (seekEl.value / 1000) * video.duration;
      });
    }
  }

  if (playBtn) playBtn.addEventListener("click", function () { player.playPause(); });
  if (speedEl) speedEl.addEventListener("change", function () { player.setRate(parseFloat(speedEl.value)); });
  if (volumeEl) volumeEl.addEventListener("input", function () { player.setVolume(parseFloat(volumeEl.value)); });

  // Space: play/pause. Arrows: skip 5 s. Not while typing or on a focused control.
  if (playBtn) {
    document.addEventListener("keydown", function (e) {
      if (!player.ready || e.altKey || e.ctrlKey || e.metaKey || isTyping(e.target)) return;
      if (e.target.closest && e.target.closest('button, a, [role="tab"], summary')) {
        if (e.code === "Space") return;
      }
      if (e.code === "Space") { e.preventDefault(); player.playPause(); }
      else if (e.key === "ArrowRight" && !e.target.closest('[role="tab"]')) { e.preventDefault(); player.seek(player.current() + 5, false); }
      else if (e.key === "ArrowLeft" && !e.target.closest('[role="tab"]')) { e.preventDefault(); player.seek(player.current() - 5, false); }
    });
  }

  // ---------------------------------------------------------------------------
  // Segments: highlight while playing, click to play
  // ---------------------------------------------------------------------------
  // The playing sentence must stand out clearly from the hover tint (ink-50).
  var ACTIVE = ["!bg-ink-100", "!shadow-[inset_4px_0_0_#093c5b]"];
  var ACTIVE_TIME = ["text-ink-700", "font-semibold"];
  var currentSegment = null;
  function setActive(seg, on) {
    ACTIVE.forEach(function (c) { seg.classList.toggle(c, on); });
    var t = seg.querySelector(".segment-time");
    if (t) {
      ACTIVE_TIME.forEach(function (c) { t.classList.toggle(c, on); });
      t.classList.toggle("text-stone-500", !on);
    }
  }
  function highlightSegment(time) {
    if (currentSegment && document.body.contains(currentSegment)) {
      var s = parseFloat(currentSegment.dataset.start);
      var en = parseFloat(currentSegment.dataset.end);
      if (time >= s && time < en) return;
      setActive(currentSegment, false);
    }
    currentSegment = null;
    var segments = document.querySelectorAll(".segment");
    for (var i = 0; i < segments.length; i++) {
      var seg = segments[i];
      if (time >= parseFloat(seg.dataset.start) && time < parseFloat(seg.dataset.end)) {
        setActive(seg, true);
        currentSegment = seg;
        seg.scrollIntoView({ behavior: "smooth", block: "nearest" });
        break;
      }
    }
  }

  var segmentsContainer = $("segments-container");
  if (segmentsContainer) {
    segmentsContainer.addEventListener("click", function (e) {
      var speakerBtn = e.target.closest(".segment-speaker-btn");
      if (speakerBtn) {
        showSpeakerModal(speakerBtn.dataset.speaker, parseInt(speakerBtn.dataset.index, 10), false, speakerBtn);
        return;
      }
      var segment = e.target.closest(".segment");
      if (segment && config.editMode && e.target.closest(".segment-text")) {
        openEditor(segment);
        return;
      }
      if (segment && (e.target.closest(".segment-time") || e.target.closest(".segment-text"))) {
        if (window.getSelection && String(window.getSelection()).length) return; // selecting text
        player.seek(parseFloat(segment.dataset.start), true);
      }
    });
  }

  // The "Flagged only" filter appears as soon as a sentence is flagged and
  // goes away with the last flag (rows are swapped by htmx, no reload).
  var flagFilter = $("flag-filter");
  if (segmentsContainer && flagFilter && !/[?&]flagged=1/.test(location.search)) {
    segmentsContainer.addEventListener("htmx:afterSwap", function () {
      flagFilter.hidden = !segmentsContainer.querySelector('[aria-pressed="true"]');
    });
  }

  // ---------------------------------------------------------------------------
  // Edit page (config.editMode): a click on a sentence opens it for editing,
  // the time still plays from there.
  // ---------------------------------------------------------------------------
  // Somebody else saved this sentence first: show their text and let the user choose.
  function showConflict(segment, box, text, data, retry) {
    var old = box.querySelector(".segment-conflict");
    if (old) old.remove();
    var note = el("div", { class: "segment-conflict mt-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900", role: "alert" });
    if (data.reload) {
      // The sentences were replaced as a whole; this one no longer exists as it was.
      note.appendChild(el("p", { class: "font-medium" }, i18n.conflictReload));
      box.appendChild(note);
      return;
    }
    note.appendChild(el("p", { class: "font-medium" }, i18n.conflictChanged.replace("%s", data.author)));
    note.appendChild(el("p", { class: "mt-1 text-stone-800" }, data.text));
    var row = el("div", { class: "mt-2 flex flex-wrap gap-2" });
    var useTheirs = el("button", { type: "button", class: "rounded-md bg-white px-3 py-1.5 text-sm font-medium text-stone-800 ring-1 ring-inset ring-stone-300 hover:bg-stone-50" }, i18n.conflictUseCurrent);
    var keepMine = el("button", { type: "button", class: "rounded-md px-3 py-1.5 text-sm font-medium text-amber-900 hover:bg-amber-100" }, i18n.conflictKeepMine);
    row.appendChild(useTheirs);
    row.appendChild(keepMine);
    note.appendChild(row);
    box.appendChild(note);
    useTheirs.addEventListener("click", function () {
      segment.dataset.revision = String(data.revision);
      text.textContent = data.text;
      closeEditor(segment, true);
    });
    keepMine.addEventListener("click", function () {
      // Saving against the revision just seen is a deliberate overwrite.
      segment.dataset.revision = String(data.revision);
      retry();
    });
  }

  function closeEditor(segment, focus) {
    var box = segment.querySelector(".segment-editor");
    var text = segment.querySelector(".segment-text");
    if (box) box.remove();
    text.hidden = false;
    if (focus) text.focus();
  }

  function openEditor(segment) {
    if (segment.querySelector(".segment-editor")) return;
    var text = segment.querySelector(".segment-text");
    var value = text.textContent.trim();
    var box = el("div", { class: "segment-editor py-1" });
    var area = el("textarea", {
      "aria-label": i18n.editSentence,
      rows: String(Math.max(2, Math.ceil(value.length / 80))),
      class: "block w-full rounded-md border-0 px-3 py-2 text-[15px] leading-7 text-stone-900 ring-1 ring-inset ring-stone-300 focus:ring-2 focus:ring-inset focus:ring-ink-600",
    });
    area.value = value;
    var row = el("div", { class: "mt-2 flex flex-wrap items-center gap-2" });
    var save = el("button", { type: "button", class: "rounded-md bg-ink-600 px-3 py-1.5 text-sm font-semibold text-white hover:bg-ink-500 disabled:opacity-50" }, i18n.save);
    var cancel = el("button", { type: "button", class: "rounded-md px-3 py-1.5 text-sm font-medium text-stone-700 hover:bg-stone-100" }, i18n.cancel);
    row.appendChild(save);
    row.appendChild(cancel);
    row.appendChild(el("span", { class: "text-xs text-stone-500" }, i18n.editHint));
    box.appendChild(area);
    box.appendChild(row);
    text.hidden = true;
    text.parentNode.insertBefore(box, text.nextSibling);
    area.focus();

    var submit = function () {
      var form = new FormData();
      form.append("segment_index", segment.dataset.index);
      form.append("text", area.value);
      form.append("revision", segment.dataset.revision);
      save.disabled = true;
      post(urls.save, form, { "HX-Request": "true" })
        .then(function (r) {
          if (r.status === 409) {
            return r.json().then(function (data) {
              save.disabled = false;
              showConflict(segment, box, text, data, submit);
            });
          }
          if (!r.ok) throw new Error("save failed");
          segment.dataset.revision = noteRevision(r, segment.dataset.revision);
          text.textContent = area.value.trim();
          closeEditor(segment, true);
          // The full-text tab mirrors what the server now stores.
          var full = $("full-text");
          if (full) {
            full.value = Array.prototype.map.call(document.querySelectorAll(".segment-text"), function (t) {
              return t.textContent.trim();
            }).join(" ");
          }
          toast("success", i18n.segmentSaved);
        })
        .catch(function () {
          save.disabled = false;
          toast("error", i18n.saveFailed);
        });
    };
    save.addEventListener("click", submit);
    cancel.addEventListener("click", function () { closeEditor(segment, true); });
    area.addEventListener("keydown", function (e) {
      if (e.key === "Escape") { e.preventDefault(); closeEditor(segment, true); }
      else if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); submit(); }
    });
  }

  if (segmentsContainer && config.editMode) {
    segmentsContainer.addEventListener("keydown", function (e) {
      if (e.key !== "Enter" || !e.target.classList.contains("segment-text")) return;
      e.preventDefault();
      openEditor(e.target.closest(".segment"));
    });
  }

  // ---------------------------------------------------------------------------
  // Search in text and speaker names: highlight matches, step through them
  // (prev/next, Enter / Shift+Enter)
  // ---------------------------------------------------------------------------
  var searchInput = $("segment-search");
  if (searchInput) {
    var countEl = $("search-count");
    var prevBtn = $("search-prev");
    var nextBtn = $("search-next");
    var MATCH = ["bg-amber-100/70"];
    var CURRENT = ["ring-2", "ring-inset", "ring-amber-400"];
    var matches = [];
    var position = -1;

    var clearMarks = function () {
      document.querySelectorAll(".segment").forEach(function (seg) {
        MATCH.concat(CURRENT).forEach(function (c) { seg.classList.remove(c); });
      });
    };
    var showPosition = function () {
      CURRENT.forEach(function (c) { matches.forEach(function (m) { m.classList.remove(c); }); });
      if (position >= 0 && matches[position]) {
        CURRENT.forEach(function (c) { matches[position].classList.add(c); });
        matches[position].scrollIntoView({ behavior: "smooth", block: "center" });
      }
      countEl.textContent = matches.length ? (position + 1) + "/" + matches.length : (searchInput.value.trim() ? i18n.noMatches : "");
      prevBtn.disabled = nextBtn.disabled = matches.length === 0;
    };
    var runSearch = function () {
      var query = searchInput.value.trim().toLowerCase();
      clearMarks();
      matches = [];
      position = -1;
      if (query) {
        // The speaker counts as well as the text. A query that is exactly a
        // speaker's name matches that speaker only ("SPEAKER_01" must not also
        // find "SPEAKER_010", nor "Jan" find "Jana").
        var speakerOf = function (seg) {
          var btn = seg.querySelector(".segment-speaker-btn");
          return btn ? (btn.dataset.speaker || "").toLowerCase() : "";
        };
        var exactSpeaker = false;
        document.querySelectorAll(".segment").forEach(function (seg) {
          if (speakerOf(seg) === query) exactSpeaker = true;
        });
        document.querySelectorAll(".segment").forEach(function (seg) {
          var text = seg.querySelector(".segment-text");
          var speaker = speakerOf(seg);
          var speakerMatch = exactSpeaker ? speaker === query : (speaker !== "" && speaker.indexOf(query) !== -1);
          if ((text && text.textContent.toLowerCase().indexOf(query) !== -1) || speakerMatch) {
            matches.push(seg);
            MATCH.forEach(function (c) { seg.classList.add(c); });
          }
        });
        if (matches.length) position = 0;
      }
      showPosition();
    };
    var step = function (delta) {
      if (!matches.length) return;
      position = (position + delta + matches.length) % matches.length;
      showPosition();
    };
    var timer = null;
    searchInput.addEventListener("input", function () {
      clearTimeout(timer);
      timer = setTimeout(runSearch, 150);
    });
    searchInput.addEventListener("keydown", function (e) {
      if (e.key === "Enter") { e.preventDefault(); clearTimeout(timer); if (!matches.length) runSearch(); else step(e.shiftKey ? -1 : 1); }
      else if (e.key === "Escape") { searchInput.value = ""; runSearch(); }
    });
    prevBtn.addEventListener("click", function () { step(-1); });
    nextBtn.addEventListener("click", function () { step(1); });
  }

  // ---------------------------------------------------------------------------
  // Speakers: rename everywhere (names in headings and the side panel),
  // assign or change one sentence (button in the row). Reload after saving.
  // ---------------------------------------------------------------------------
  document.addEventListener("click", function (e) {
    var badge = e.target.closest(".speaker-badge");
    if (badge) showSpeakerModal(badge.dataset.speaker, -1, true, badge);
  });

  function renameSpeaker(oldName, newName, scope, segmentIndex) {
    var form = new FormData();
    var url;
    if (scope === "all") {
      url = urls.renameSpeaker;
      form.append("old_name", oldName);
      form.append("new_name", newName);
      form.append("revision", config.revision);
    } else {
      url = urls.save;
      form.append("segment_index", segmentIndex);
      form.append("speaker", newName);
      var row = $("segment-row-" + segmentIndex);
      if (row && row.dataset.revision) form.append("revision", row.dataset.revision);
    }
    post(url, form, { "HX-Request": "true" })
      .then(function (r) {
        if (r.ok) location.reload();
        else if (r.status === 409) toast("error", i18n.conflictReload);
        else toast("error", i18n.failedRenameSpeaker);
      })
      .catch(function () { toast("error", i18n.failedRenameSpeaker); });
  }

  function el(tag, attrs, text) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function showSpeakerModal(oldName, segmentIndex, fromList, opener) {
    closeSpeakerModal();
    var sameSpeaker = oldName
      ? Array.prototype.filter.call(document.querySelectorAll(".segment-speaker-btn"), function (b) {
          return b.dataset.speaker === oldName;
        }).length
      : 0;
    var showScope = !fromList && oldName && sameSpeaker > 1;

    var modal = el("div", { id: "speaker-modal", class: "fixed inset-0 z-50 overflow-y-auto" });
    var wrap = el("div", { class: "flex min-h-full items-center justify-center p-4" });
    var backdrop = el("div", { class: "fixed inset-0 bg-stone-900/40" });
    var dialog = el("div", {
      class: "relative w-full max-w-sm rounded-lg bg-white p-6 shadow-xl",
      role: "dialog", "aria-modal": "true", "aria-labelledby": "speaker-modal-title",
    });
    var title = fromList ? i18n.renameSpeakerAllSegments : (oldName ? i18n.editSpeaker : i18n.assignSpeaker);
    dialog.appendChild(el("h2", { id: "speaker-modal-title", class: "mb-4 text-lg font-display font-semibold text-stone-900" }, title));

    var label = el("label", { for: "new-speaker-name", class: "mb-1 block text-sm font-medium text-stone-700" }, i18n.speakerName);
    var input = el("input", {
      type: "text", id: "new-speaker-name", maxlength: "100", placeholder: i18n.speakerPlaceholder,
      class: "block w-full rounded-md border-0 px-3 py-1.5 text-sm text-stone-900 ring-1 ring-inset ring-stone-300 placeholder:text-stone-500 focus:ring-2 focus:ring-inset focus:ring-ink-600",
    });
    input.value = oldName || "";
    dialog.appendChild(label);
    dialog.appendChild(input);

    if (showScope) {
      var fieldset = el("fieldset", { class: "mt-4" });
      fieldset.appendChild(el("legend", { class: "mb-2 text-sm font-medium text-stone-700" }, i18n.applyTo));
      [["single", i18n.justThisSegment, true], ["all", i18n.allSegmentsOf + " “" + oldName + "”", false]].forEach(function (opt) {
        var row = el("label", { class: "mt-1 flex items-center gap-2 text-sm text-stone-700" });
        var radio = el("input", { type: "radio", name: "rename-scope", value: opt[0], class: "h-4 w-4 text-ink-600 focus:ring-ink-600" });
        radio.checked = opt[2];
        row.appendChild(radio);
        row.appendChild(document.createTextNode(opt[1]));
        fieldset.appendChild(row);
      });
      dialog.appendChild(fieldset);
    }

    var buttons = el("div", { class: "mt-6 flex justify-end gap-2" });
    var cancel = el("button", { type: "button", class: "rounded-md px-3 py-2 text-sm font-medium text-stone-700 hover:bg-stone-100" }, i18n.cancel);
    var save = el("button", { type: "button", class: "rounded-md bg-ink-600 px-3 py-2 text-sm font-semibold text-white hover:bg-ink-500" }, i18n.save);
    buttons.appendChild(cancel);
    buttons.appendChild(save);
    dialog.appendChild(buttons);

    wrap.appendChild(backdrop);
    wrap.appendChild(dialog);
    modal.appendChild(wrap);
    document.body.appendChild(modal);
    modal._opener = opener;

    var submit = function () {
      var newName = input.value.trim();
      var checked = modal.querySelector('input[name="rename-scope"]:checked');
      var scope = fromList ? "all" : (checked ? checked.value : "single");
      closeSpeakerModal();
      if (!newName && oldName && !fromList) {
        if (confirm(i18n.removeSpeakerLabel)) renameSpeaker(oldName, "", "single", segmentIndex);
        return;
      }
      if (newName && newName !== oldName) renameSpeaker(oldName, newName, scope, segmentIndex);
    };
    backdrop.addEventListener("click", closeSpeakerModal);
    cancel.addEventListener("click", closeSpeakerModal);
    save.addEventListener("click", submit);
    input.addEventListener("keydown", function (e) {
      if (e.key === "Enter") { e.preventDefault(); submit(); }
    });
    modal.addEventListener("keydown", function (e) {
      if (e.key === "Escape") { e.preventDefault(); closeSpeakerModal(); }
      if (e.key === "Tab") { // keep focus inside the dialog
        var focusable = dialog.querySelectorAll("input, button");
        var first = focusable[0];
        var last = focusable[focusable.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    });
    setTimeout(function () { input.focus(); input.select(); }, 30);
  }

  function closeSpeakerModal() {
    var modal = $("speaker-modal");
    if (!modal) return;
    var opener = modal._opener;
    modal.remove();
    if (opener && document.body.contains(opener)) opener.focus();
  }

  // ---------------------------------------------------------------------------
  // Tags: add with autocomplete (the list is replaced by the server partial)
  // ---------------------------------------------------------------------------
  var tagForm = $("tag-form");
  if (tagForm) {
    var tagInput = $("tag-input");
    var list = $("tag-suggestions");
    var active = -1;
    var setSuggestions = function (items) {
      list.innerHTML = "";
      active = -1;
      items.forEach(function (name, i) {
        var li = el("li", { role: "option", id: "tag-opt-" + i, class: "cursor-pointer px-3 py-1.5 text-sm text-stone-700 hover:bg-stone-100" }, name);
        li.addEventListener("mousedown", function (e) { e.preventDefault(); tagInput.value = name; addTag(); });
        list.appendChild(li);
      });
      list.hidden = items.length === 0;
      tagInput.setAttribute("aria-expanded", items.length ? "true" : "false");
      tagInput.removeAttribute("aria-activedescendant");
    };
    var moveActive = function (delta) {
      var options = list.querySelectorAll("[role=option]");
      if (!options.length) return;
      if (active >= 0) options[active].classList.remove("bg-stone-100");
      active = (active + delta + options.length) % options.length;
      options[active].classList.add("bg-stone-100");
      tagInput.setAttribute("aria-activedescendant", options[active].id);
    };
    var tagTimer = null;
    tagInput.addEventListener("input", function () {
      clearTimeout(tagTimer);
      var q = tagInput.value.trim();
      if (!q) { setSuggestions([]); return; }
      tagTimer = setTimeout(function () {
        fetch(urls.tagAutocomplete + "?q=" + encodeURIComponent(q))
          .then(function (r) { return r.json(); })
          .then(setSuggestions)
          .catch(function () { setSuggestions([]); });
      }, 250);
    });
    tagInput.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown") { e.preventDefault(); moveActive(1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); moveActive(-1); }
      else if (e.key === "Escape") { setSuggestions([]); }
      else if (e.key === "Enter" && active >= 0) {
        e.preventDefault();
        tagInput.value = list.querySelectorAll("[role=option]")[active].textContent;
        addTag();
      }
    });
    tagInput.addEventListener("blur", function () { setTimeout(function () { setSuggestions([]); }, 100); });
    tagForm.addEventListener("submit", function (e) { e.preventDefault(); addTag(); });

    var addTag = function () {
      var name = tagInput.value.trim();
      if (!name) return;
      tagInput.value = "";
      setSuggestions([]);
      var form = new FormData();
      form.append("name", name);
      post(urls.addTag, form).then(function (r) {
        if (!r.ok) { toast("error", i18n.saveFailed); return null; }
        return r.text();
      }).then(function (html) {
        if (!html) return;
        var current = $("tag-list");
        current.outerHTML = html;
        if (window.htmx) window.htmx.process($("tag-list"));
      });
    };
  }

  // ---------------------------------------------------------------------------
  // Summaries: generate, follow the job by its id, delete
  // ---------------------------------------------------------------------------
  var summaryForm = $("generate-summary-form");
  var generateBtn = $("generate-summary-btn");

  function setGenerating(on) {
    if (!generateBtn) return;
    generateBtn.disabled = on;
    generateBtn.querySelector("[data-label]").textContent = on ? i18n.generating : i18n.generate;
  }
  function hideProgress() {
    var c = $("summary-progress-container");
    if (c) c.hidden = true;
  }

  function summaryUrl(id) {
    return urls.summaries.replace("/summaries/", "/summaries/" + id + "/");
  }

  function deleteSummary(id, silent) {
    if (!silent && !confirm(i18n.confirmDeleteSummary)) return;
    fetch(summaryUrl(id), { method: "DELETE", headers: { "X-CSRFToken": csrf() } })
      .then(function (r) { return r.json(); })
      .then(function (data) { if (data.success && !silent) location.reload(); })
      .catch(function () {});
  }

  // Polls the summaries endpoint and tracks one result by id (not "the newest").
  function followSummary(resultId, isLarge) {
    var maxPolls = 900; // 900 * 2 s = 30 min (CPU model on long texts)
    var polls = 0;
    var container = $("summary-progress-container");
    var bar = $("progress-bar");
    var stats = $("progress-stats");
    var queueMsg = $("summary-queue-message");
    var section = $("summary-progress-section");
    container.hidden = false;
    if (isLarge) $("cpu-model-warning").hidden = false;
    setGenerating(true);

    var interval = setInterval(function () {
      polls += 1;
      if (polls > maxPolls) {
        clearInterval(interval);
        hideProgress();
        setGenerating(false);
        toast("warning", i18n.summaryTimeout);
        return;
      }
      fetch(urls.summaries)
        .then(function (r) { return r.json(); })
        .then(function (data) {
          var summary = (data.summaries || []).filter(function (s) { return s.id === resultId; })[0];
          if (!summary) return;
          if (summary.status === "queued") {
            queueMsg.hidden = false;
            section.hidden = true;
            return;
          }
          queueMsg.hidden = true;
          section.hidden = false;
          if (data.progress && summary.status === "processing") {
            var p = data.progress;
            var pct = Math.min(95, Math.round((p.tokens_generated / p.estimated_total) * 100));
            bar.style.width = pct + "%";
            stats.textContent = p.tokens_generated + " / ~" + p.estimated_total + " tokens (" + Math.round(p.elapsed_seconds) + " s)";
          }
          if (summary.is_large_model) $("cpu-model-warning").hidden = false;
          if (summary.status === "completed") {
            clearInterval(interval);
            bar.style.width = "100%";
            stats.textContent = i18n.done;
            setTimeout(function () {
              window.location.hash = "summary";
              location.reload();
            }, 800);
          } else if (summary.status === "failed") {
            clearInterval(interval);
            hideProgress();
            setGenerating(false);
            toast("error", i18n.summaryFailedPrefix + " " + (summary.error || i18n.unknownError));
            deleteSummary(summary.id, true); // keep the list clean
          }
        })
        .catch(function () { /* keep polling on network errors */ });
    }, 2000);
  }

  if (summaryForm) {
    summaryForm.addEventListener("submit", function (e) {
      e.preventDefault();
      var form = new FormData(summaryForm);
      setGenerating(true);
      post(urls.generateSummary, form)
        .then(function (r) { return r.json(); })
        .then(function (data) {
          if (data.success && data.result_id) {
            followSummary(data.result_id, false);
          } else {
            var msg = data.error_code === "ollama_unavailable" ? i18n.ollamaUnavailable : (data.error || i18n.unknownError);
            toast("error", msg);
            setGenerating(false);
          }
        })
        .catch(function () {
          toast("error", i18n.summaryNetworkError);
          setGenerating(false);
        });
    });
  }

  // Resume after a reload while a summary is still being generated.
  if (config.processingSummaryId && $("summary-progress-container")) {
    followSummary(config.processingSummaryId, config.processingSummaryLarge);
  }
})();
