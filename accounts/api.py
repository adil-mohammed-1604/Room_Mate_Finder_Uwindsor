# Owner: Nazim Ali Firdous
"""Small JSON API for the account pages (our own, no outside services).

The login, sign-up, forgot-password, guest and logout forms are sent here by
static/js/auth-api.js with fetch(), and each view answers with JSON instead of an HTML page:

    POST /accounts/api/login/           {"email", "password", "next"}
    POST /accounts/api/signup/          {"email", "password1", "password2"}
    POST /accounts/api/password-reset/  {"email"}
    POST /accounts/api/guest/
    POST /accounts/api/logout/
    GET  /accounts/api/me/              who is logged in

Success: {"ok": true, "redirect": "/next/page/", ...}
Errors:  {"ok": false, "errors": {"field": ["message"], "__all__": ["form-wide message"]}}, status 400

The pages still work without JavaScript: the same forms post to the normal views.
CSRF protection stays on; the script sends the token in the X-CSRFToken header.
Open DevTools > Network > Fetch/XHR to watch the calls.
"""
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.http import JsonResponse
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_POST

from .auth import BACKEND, send_password_reset_email
from .forms import LoginForm, PasswordResetRequestForm, SignUpForm
from .guest import create_guest_user
from .views import safe_next


def _errors(form):
    """{"field": ["message", ...]}; form-wide errors use the key "__all__"."""
    return {field: [e["message"] for e in errs] for field, errs in form.errors.get_json_data().items()}


def _bad(form):
    return JsonResponse({"ok": False, "errors": _errors(form)}, status=400)


def _user(user):
    return {"email": user.email, "is_superuser": user.is_superuser, "is_guest": user.is_guest}


@require_POST
def api_login(request):
    form = LoginForm(request, data=request.POST)
    if not form.is_valid():
        return _bad(form)
    login(request, form.user, backend=BACKEND)
    return JsonResponse({"ok": True, "user": _user(form.user), "redirect": safe_next(request, request.POST.get("next", ""))})


@require_POST
def api_signup(request):
    if request.user.is_authenticated and request.user.is_guest:
        logout(request)  # a guest who wants an account is signed out first
    form = SignUpForm(request.POST)
    if not form.is_valid():
        return _bad(form)
    user = form.save()
    login(request, user, backend=BACKEND)
    messages.success(request, _("Welcome! Create your profile to get started."))
    return JsonResponse({"ok": True, "user": _user(user), "redirect": reverse("profile_create")}, status=201)


@require_POST
def api_password_reset(request):
    form = PasswordResetRequestForm(request.POST)
    if not form.is_valid():
        return _bad(form)
    # Same answer whether or not the address exists, so emails cannot be guessed
    send_password_reset_email(request, form.cleaned_data["email"])
    return JsonResponse({"ok": True, "redirect": reverse("password_reset_done")})


@require_POST
def api_guest(request):
    """Guest login: browse-only account, no email or password needed."""
    if request.user.is_authenticated:
        return JsonResponse({"ok": True, "user": _user(request.user), "redirect": reverse("home")})
    user = create_guest_user()
    login(request, user, backend=BACKEND)
    messages.info(request, _("You are browsing as a guest. Create a free account to unlock everything."))
    return JsonResponse({"ok": True, "user": _user(user), "redirect": reverse("home")}, status=201)


@require_POST
def api_logout(request):
    logout(request)
    return JsonResponse({"ok": True, "redirect": reverse(settings.LOGOUT_REDIRECT_URL)})


@require_GET
def api_me(request):
    if not request.user.is_authenticated:
        return JsonResponse({"authenticated": False})
    return JsonResponse({"authenticated": True, "user": _user(request.user)})
