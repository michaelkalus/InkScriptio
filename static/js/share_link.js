// Copy button for the link of the organization (shown once after it is created).
(function () {
  "use strict";
  var input = document.getElementById("link-url");
  var button = document.getElementById("link-copy");
  var box = document.getElementById("link-once");
  if (!input || !button) return;
  // This page answered the form that made the link. Point the address bar at
  // the sharing page, so a reload does not send the form again (and replace
  // the link that was just copied).
  if (box && box.dataset.pageUrl && window.history.replaceState) {
    window.history.replaceState(null, "", box.dataset.pageUrl);
  }
  input.addEventListener("focus", function () { input.select(); });
  button.addEventListener("click", function () {
    var done = function () { button.textContent = button.dataset.done; };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(input.value).then(done, function () { input.select(); });
    } else {
      input.select();
      if (document.execCommand("copy")) done();
    }
  });
})();
