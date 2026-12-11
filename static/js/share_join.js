// Opening a link for the organization. The token is in the fragment of the
// address, which the browser never sends to the server; this script keeps it
// for this tab (so it survives signing in) and posts it once the user confirms.
(function () {
  "use strict";
  var KEY = "inkscriptio-share-token";
  var box = document.getElementById("share-join");
  if (!box) return;
  var token = window.location.hash.replace(/^#/, "");
  try {
    if (token) {
      window.sessionStorage.setItem(KEY, token);
      window.history.replaceState(null, "", window.location.pathname);
    } else {
      token = window.sessionStorage.getItem(KEY) || "";
    }
  } catch (error) { /* storage switched off: the fragment alone still works */ }

  // Another link opened in this tab while the page is shown: start over with it
  window.addEventListener("hashchange", function () { window.location.reload(); });

  var note = document.getElementById("join-note");
  if (!token) {
    note.textContent = box.dataset.missing;
    note.hidden = false;
    return;
  }
  var form = document.getElementById("join-form");
  if (!form) return;  // not signed in yet: the token waits in this tab
  document.getElementById("join-token").value = token;
  document.getElementById("join-submit").disabled = false;
  form.addEventListener("submit", function () {
    try { window.sessionStorage.removeItem(KEY); } catch (error) { /* nothing to clear */ }
  });
})();
