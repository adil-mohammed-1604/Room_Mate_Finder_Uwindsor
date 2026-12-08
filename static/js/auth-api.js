// Owner: Nazim Ali Firdous
// Sends the login, sign-up, forgot-password, guest and logout forms to our JSON API with fetch().
//
// Any <form data-api-url="..."> is handled here:
//   1. stop the normal page reload (event.preventDefault)
//   2. POST the form fields to the API, with the CSRF token in the X-CSRFToken header
//   3. read the JSON answer: {"ok": true, "redirect": "..."} -> go to that page,
//      {"ok": false, "errors": {...}} -> show the messages under the right fields
//
// Open DevTools > Network > Fetch/XHR to watch the calls; Application > Cookies shows sessionid and csrftoken.
// Without JavaScript (or if the server can't be reached) the form simply posts to the normal page.
(function () {
    function clearErrors(form) {
        form.querySelectorAll('[data-api-error]').forEach(function (el) { el.remove(); });
    }

    function showErrors(form, errors) {
        clearErrors(form);
        Object.keys(errors).forEach(function (name) {
            var field = name === '__all__' ? null : form.querySelector('[name="' + name + '"]');
            var box = field && field.closest('.mb-3');
            errors[name].forEach(function (message) {
                var div = document.createElement('div');
                div.setAttribute('data-api-error', '');
                div.textContent = message;
                if (box) {
                    div.className = 'text-danger small mt-1';
                    box.appendChild(div);
                } else {
                    div.className = 'alert alert-danger py-2';
                    form.insertBefore(div, form.firstElementChild.nextSibling);
                }
            });
        });
    }

    document.addEventListener('submit', async function (event) {
        var form = event.target;
        var url = form.getAttribute('data-api-url');
        if (!url || !window.fetch) { return; }
        event.preventDefault();

        var button = form.querySelector('[type="submit"]');
        if (button) { button.disabled = true; }
        var token = form.querySelector('[name="csrfmiddlewaretoken"]');

        try {
            var response = await fetch(url, {
                method: 'POST',
                body: new FormData(form),
                headers: { 'X-CSRFToken': token ? token.value : '', 'Accept': 'application/json' },
                credentials: 'same-origin'
            });
            var data = await response.json();
            if (data.ok) {
                window.location.href = data.redirect;
                return;
            }
            showErrors(form, data.errors || {});
        } catch (error) {
            // Network or server error: fall back to the normal form post
            form.removeAttribute('data-api-url');
            form.submit();
            return;
        }
        if (button) { button.disabled = false; }
    });
})();
