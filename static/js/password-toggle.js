// Show / hide password button on the login, sign-up and new-password pages
// (a button with data-toggle-password inside a Bootstrap input-group).
document.addEventListener('click', function (event) {
    var button = event.target.closest('[data-toggle-password]');
    if (!button) { return; }
    var input = button.closest('.input-group').querySelector('input');
    var show = input.type === 'password';
    input.type = show ? 'text' : 'password';
    button.querySelector('i').className = show ? 'bi bi-eye-slash' : 'bi bi-eye';
});
