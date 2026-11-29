/* One-page checkout: keep typed details when a gift card is redeemed first. */
(function () {
    'use strict';
    document.addEventListener('submit', function (event) {
        const form = event.target;
        if (!form.matches || !form.matches('form[data-ca-copy-from]')) return;
        const source = document.querySelector(form.getAttribute('data-ca-copy-from'));
        if (!source) return;
        form.querySelectorAll('input[data-ca-copied]').forEach(function (el) { el.remove(); });
        source.querySelectorAll('input, select, textarea').forEach(function (field) {
            if (!field.name || field.disabled || field.name === 'csrfmiddlewaretoken' || field.name === 'payment'
                || field.name.indexOf('confirm_') === 0 || field.name.indexOf('payment_') === 0) return;
            if ((field.type === 'checkbox' || field.type === 'radio') && !field.checked) return;
            if (field.type === 'submit' || field.type === 'button' || field.type === 'file') return;
            const values = field.tagName === 'SELECT' && field.multiple
                ? Array.from(field.selectedOptions).map(function (o) { return o.value; })
                : [field.value];
            values.forEach(function (value) {
                const copy = document.createElement('input');
                copy.type = 'hidden';
                copy.name = field.name;
                copy.value = value;
                copy.setAttribute('data-ca-copied', '');
                form.appendChild(copy);
            });
        });
    }, true);
})();
