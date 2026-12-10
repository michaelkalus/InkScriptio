// Ask before following a link or submitting a form that carries data-confirm.
// Replaces inline onclick/onsubmit handlers, which the CSP blocks.
(function () {
    document.addEventListener('click', function (event) {
        var link = event.target.closest('a[data-confirm]');
        if (link && !window.confirm(link.dataset.confirm)) {
            event.preventDefault();
        }
    });
    document.addEventListener('submit', function (event) {
        var form = event.target.closest('form[data-confirm]');
        if (form && !window.confirm(form.dataset.confirm)) {
            event.preventDefault();
        }
    });
})();
