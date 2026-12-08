# Owner: Nazim Ali Firdous
"""Our own email + password authentication.

Everything about logging in lives here, instead of Django's ready-made login views and forms:
- EmailBackend: checks an email and a password and returns the user (set in AUTHENTICATION_BACKENDS).
- make_reset_token / check_reset_token: the one-time token in the password reset link.
- send_password_reset_email: builds and sends the "reset your password" email.

Passwords are still stored hashed (PBKDF2, see PASSWORD_HASHERS in settings.py); we never keep plain text.
"""
import time

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils.crypto import constant_time_compare, salted_hmac
from django.utils.encoding import force_bytes
from django.utils.http import base36_to_int, int_to_base36, urlsafe_base64_encode

BACKEND = "accounts.auth.EmailBackend"

# Values passed to the password reset email templates (change them in settings.py)
RESET_EMAIL_CONTEXT = {
    "brand_name": settings.SITE_NAME,
    "support_email": settings.SUPPORT_EMAIL,
    "expiry_hours": settings.PASSWORD_RESET_TIMEOUT // 3600,
}


def normalize_email(email):
    return (email or "").strip().lower()


class EmailBackend:
    """Logs a user in with their email address and password."""

    def authenticate(self, request, email=None, password=None, username=None, **kwargs):
        # `username` is accepted too, because Django's test client calls login(username=..., password=...)
        email = normalize_email(email or username)
        if not email or password is None:
            return None
        User = get_user_model()
        user = User.objects.filter(email__iexact=email).first()
        if user is None:
            # Hash anyway so a wrong email takes as long as a wrong password (emails can't be guessed by timing)
            make_password(password)
            return None
        if user.is_active and user.check_password(password):
            return user
        return None

    def get_user(self, user_id):
        """Loads the signed-in user from the session on every request."""
        user = get_user_model().objects.filter(pk=user_id).first()
        return user if user is not None and user.is_active else None


# ---------- password reset token ----------
# The token is "<time>-<signature>". The signature covers the user's current password hash and
# last login, so the link stops working once the password is changed (it can only be used once).

def _reset_signature(user, timestamp):
    last_login = "" if user.last_login is None else user.last_login.replace(microsecond=0, tzinfo=None)
    value = f"{user.pk}{user.password}{last_login}{timestamp}{user.email}"
    return salted_hmac("accounts.auth.reset", value, algorithm="sha256").hexdigest()[::2]


def make_reset_token(user):
    timestamp = int(time.time())
    return f"{int_to_base36(timestamp)}-{_reset_signature(user, timestamp)}"


def check_reset_token(user, token):
    if not user or not token or "-" not in token:
        return False
    ts_b36, _, signature = token.partition("-")
    try:
        timestamp = base36_to_int(ts_b36)
    except ValueError:
        return False
    if not constant_time_compare(_reset_signature(user, timestamp), signature):
        return False
    return 0 <= time.time() - timestamp <= settings.PASSWORD_RESET_TIMEOUT


def send_password_reset_email(request, email):
    """Emails a reset link if the address belongs to a real account. Says nothing either way."""
    User = get_user_model()
    for user in User.objects.filter(email__iexact=normalize_email(email), is_active=True, is_guest=False):
        if not user.has_usable_password():
            continue
        context = {
            "user": user,
            "uid": urlsafe_base64_encode(force_bytes(user.pk)),
            "token": make_reset_token(user),
            "protocol": "https" if request.is_secure() else "http",
            "domain": request.get_host(),
            **RESET_EMAIL_CONTEXT,
        }
        subject = "".join(render_to_string("registration/password_reset_subject.txt", context).splitlines())
        body = render_to_string("registration/password_reset_email.html", context)
        html = render_to_string("registration/password_reset_email_html.html", context)
        message = EmailMultiAlternatives(subject, body, None, [user.email])
        message.attach_alternative(html, "text/html")
        message.send()
