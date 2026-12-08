"""Guest accounts: a throw-away login with browse-only access.

A guest can browse profiles and see full profile details, and has a visit history.
A guest cannot create or edit a profile, upload files, send requests or use the shortlist.
Guest accounts have no usable password and are deleted automatically after a day.
"""
import uuid
from datetime import timedelta
from functools import wraps

from django.contrib import messages
from django.contrib.auth import REDIRECT_FIELD_NAME
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import redirect
from django.utils import timezone
from django.utils.translation import gettext as _

GUEST_DOMAIN = "guest.invalid"
GUEST_LIFETIME = timedelta(days=1)


def create_guest_user():
    from .models import User

    User.objects.filter(is_guest=True, date_joined__lt=timezone.now() - GUEST_LIFETIME).delete()
    user = User(email=f"guest-{uuid.uuid4().hex[:12]}@{GUEST_DOMAIN}", is_guest=True)
    user.set_unusable_password()
    user.save()
    return user


def member_required(view):
    """Like login_required, but guests are sent to the sign-up page instead."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        user = request.user
        if not user.is_authenticated:
            return redirect_to_login(request.get_full_path(), redirect_field_name=REDIRECT_FIELD_NAME)
        if user.is_guest:
            messages.info(request, _("You are browsing as a guest. Create a free account to use this feature."))
            return redirect("signup")
        return view(request, *args, **kwargs)

    return wrapper
