"""Small JSON API for the account flow, visible in the browser DevTools Network tab.

POST /accounts/api/login/, /signup/, /logout/, /password-reset/ and GET /accounts/api/me/.
The pages still work without JavaScript; static/js/auth-api.js sends the same forms here with fetch().
CSRF protection stays on: the script sends the token in the X-CSRFToken header.
"""
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.http import JsonResponse
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_POST

from .guest import create_guest_user
from .forms import SignUpForm, StyledAuthenticationForm, StyledPasswordResetForm


def _errors(form):
    """{"field": ["message", ...]}; form-wide errors use the key "__all__"."""
    return {field: [e["message"] for e in errs] for field, errs in form.errors.get_json_data().items()}


def _bad(form):
    return JsonResponse({"ok": False, "errors": _errors(form)}, status=400)


def _user(user):
    return {"email": user.email, "is_superuser": user.is_superuser, "is_guest": user.is_guest}


@require_POST
def api_login(request):
    form = StyledAuthenticationForm(request, data=request.POST)
    if not form.is_valid():
        return _bad(form)
    user = form.get_user()
    login(request, user)
    target = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(target, {request.get_host()}, request.is_secure()):
        target = reverse(settings.LOGIN_REDIRECT_URL)
    return JsonResponse({"ok": True, "user": _user(user), "redirect": target})


@require_POST
def api_signup(request):
    form = SignUpForm(request.POST)
    if not form.is_valid():
        return _bad(form)
    user = form.save()
    login(request, user)
    messages.success(request, _("Welcome! Create your profile to get started."))
    return JsonResponse({"ok": True, "user": _user(user), "redirect": reverse("profile_create")}, status=201)


@require_POST
def api_guest(request):
    """Guest login: browse-only account, no email or password needed."""
    if request.user.is_authenticated:
        return JsonResponse({"ok": True, "user": _user(request.user), "redirect": reverse("home")})
    user = create_guest_user()
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    messages.info(request, _("You are browsing as a guest. Create a free account to unlock everything."))
    return JsonResponse({"ok": True, "user": _user(user), "redirect": reverse("home")}, status=201)


@require_POST
def api_logout(request):
    logout(request)
    return JsonResponse({"ok": True, "redirect": reverse(settings.LOGOUT_REDIRECT_URL)})


@require_POST
def api_password_reset(request):
    from .urls import RESET_EMAIL_CONTEXT  # same email context as the normal page

    form = StyledPasswordResetForm(request.POST)
    if not form.is_valid():
        return _bad(form)
    # Same answer whether or not the address exists, so emails cannot be guessed
    form.save(
        request=request,
        use_https=request.is_secure(),
        email_template_name="registration/password_reset_email.html",
        subject_template_name="registration/password_reset_subject.txt",
        html_email_template_name="registration/password_reset_email_html.html",
        extra_email_context=RESET_EMAIL_CONTEXT,
    )
    return JsonResponse({"ok": True, "redirect": reverse("password_reset_done")})


@require_GET
def api_me(request):
    if not request.user.is_authenticated:
        return JsonResponse({"authenticated": False})
    return JsonResponse({"authenticated": True, "user": _user(request.user)})
