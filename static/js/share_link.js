// Copy button for the link of the organization (shown once after it is created).
(function () {
  "use strict";
  var input = document.getElementById("link-url");
  var button = document.getElementById("link-copy");
  if (!input || !button) return;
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
