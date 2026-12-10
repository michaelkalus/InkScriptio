// Suggestions for the recipient field of the sharing page (only when the
// administrator allows looking colleagues up by name).
(function () {
  "use strict";
  var form = document.getElementById("share-form");
  var input = document.getElementById("share-email");
  var list = document.getElementById("share-suggestions");
  if (!form || !input || !list || !form.dataset.lookupUrl) return;

  var timer = null;
  var last = "";
  input.addEventListener("input", function () {
    var query = input.value.trim();
    if (query === last) return;
    last = query;
    clearTimeout(timer);
    if (query.length < 2) { list.replaceChildren(); return; }
    timer = setTimeout(function () {
      fetch(form.dataset.lookupUrl + "?q=" + encodeURIComponent(query), {
        credentials: "same-origin",
        headers: { "Accept": "application/json" }
      }).then(function (response) {
        return response.ok ? response.json() : { results: [] };
      }).then(function (data) {
        if (input.value.trim() !== query) return;
        list.replaceChildren.apply(list, (data.results || []).map(function (person) {
          var option = document.createElement("option");
          option.value = person.email;
          option.label = person.name + " (" + person.email + ")";
          return option;
        }));
      }).catch(function () {});
    }, 250);
  });
})();
