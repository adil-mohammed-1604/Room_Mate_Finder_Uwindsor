// Sends the login, sign-up, logout and forgot-password forms to the JSON API with fetch().
// Open DevTools > Network > Fetch/XHR to watch the calls; Application > Cookies shows sessionid and csrftoken.
// Without JavaScript the forms still post normally to the regular pages.
(function () {
    function showErrors(form, errors) {
        form.querySelectorAll('[data-api-error]').forEach(function (el) { el.remove(); });
        Object.keys(errors).forEach(function (name) {
            var field = name === '__all__' ? null : form.querySelector('[name="' + name + '"]');
            errors[name].forEach(function (message) {
                var div = document.createElement('div');
                div.setAttribute('data-api-error', '');
                if (field) {
                    div.className = 'text-danger small';
                    field.closest('.mb-3').appendChild(div);
                } else {
                    div.className = 'alert alert-danger py-2';
                    form.insertBefore(div, form.querySelector('.mb-3') || form.firstChild);
                }
                div.textContent = message;
            });
        });
    }

    // Show / hide password button (data-toggle-password inside an input-group)
    document.addEventListener('click', function (event) {
        var button = event.target.closest('[data-toggle-password]');
        if (!button) { return; }
        var input = button.closest('.input-group').querySelector('input');
        var show = input.type === 'password';
        input.type = show ? 'text' : 'password';
        button.querySelector('i').className = show ? 'bi bi-eye-slash' : 'bi bi-eye';
    });

    document.addEventListener('submit', function (event) {
        var form = event.target;
        var url = form.getAttribute('data-api-url');
        if (!url || !window.fetch) { return; }
        event.preventDefault();
        var button = form.querySelector('[type="submit"]');
        if (button) { button.disabled = true; }
        var token = form.querySelector('[name="csrfmiddlewaretoken"]');
        fetch(url, {
            method: 'POST',
            body: new FormData(form),
            headers: { 'X-CSRFToken': token ? token.value : '', 'Accept': 'application/json' },
            credentials: 'same-origin'
        }).then(function (response) {
            return response.json().then(function (data) { return { status: response.status, data: data }; });
        }).then(function (result) {
            if (result.data.ok) {
                window.location.href = result.data.redirect;
            } else {
                showErrors(form, result.data.errors || {});
                if (button) { button.disabled = false; }
            }
        }).catch(function () {
            // Network or server error: fall back to the normal form post
            form.removeAttribute('data-api-url');
            form.submit();
        });
    });
})();

