# Owner: Nazim Ali Firdous
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.decorators import user_passes_test
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.decorators import method_decorator
from django.utils.encoding import force_str
from django.utils.http import url_has_allowed_host_and_scheme, urlsafe_base64_decode
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy as _lazy
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, DeleteView, FormView, UpdateView

from .auth import BACKEND, check_reset_token, send_password_reset_email
from .forms import (
    LifestyleForm,
    LoginForm,
    PasswordResetRequestForm,
    ProfileForm,
    SetNewPasswordForm,
    SignUpForm,
    VerificationUploadForm,
)
from .guest import create_guest_user, member_required
from .models import LifestylePreference, VerificationDocument
from profiles.models import Profile


# ---------- our own login / logout / sign-up / password reset pages ----------

def safe_next(request, target):
    """Only follow ?next= links that stay on this site."""
    if target and url_has_allowed_host_and_scheme(target, {request.get_host()}, request.is_secure()):
        return target
    return reverse(settings.LOGIN_REDIRECT_URL)


def login_view(request):
    next_url = request.POST.get("next") or request.GET.get("next", "")
    if request.user.is_authenticated and request.user.is_guest:
        logout(request)  # a guest who wants to log in is signed out first
    elif request.user.is_authenticated:
        return redirect(safe_next(request, next_url))

    form = LoginForm(request, data=request.POST if request.method == "POST" else None)
    if form.is_bound and form.is_valid():
        login(request, form.user, backend=BACKEND)
        return redirect(safe_next(request, next_url))
    return render(request, "registration/login.html", {"form": form, "next": next_url})


@require_POST
def logout_view(request):
    logout(request)
    return redirect(settings.LOGOUT_REDIRECT_URL)


class SignUpView(FormView):
    """Sign-up page (class-based): create the account, log in, then go to the profile form."""

    form_class = SignUpForm
    template_name = "registration/signup.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.is_guest:
            logout(request)  # a guest who wants an account is signed out first
        if request.user.is_authenticated:
            return redirect("home")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        user = form.save()
        login(self.request, user, backend=BACKEND)
        messages.success(self.request, _("Welcome! Create your profile to get started."))
        return redirect("profile_create")


def password_reset_view(request):
    form = PasswordResetRequestForm(request.POST if request.method == "POST" else None)
    if form.is_bound and form.is_valid():
        # Same answer whether or not the address exists, so emails cannot be guessed
        send_password_reset_email(request, form.cleaned_data["email"])
        return redirect("password_reset_done")
    return render(request, "registration/password_reset_form.html", {"form": form})


def password_reset_done_view(request):
    return render(request, "registration/password_reset_done.html")


RESET_SESSION_KEY = "_password_reset_token"
RESET_URL_TOKEN = "set-password"


def password_reset_confirm_view(request, uidb64, token):
    try:
        user = get_user_model().objects.get(pk=force_str(urlsafe_base64_decode(uidb64)))
    except (TypeError, ValueError, OverflowError, get_user_model().DoesNotExist):
        user = None

    if token != RESET_URL_TOKEN:
        # Move the token from the link into the session and reload without it,
        # so the real token never leaks to other sites through the Referer header.
        if user is not None and check_reset_token(user, token):
            request.session[RESET_SESSION_KEY] = token
            return redirect("password_reset_confirm", uidb64=uidb64, token=RESET_URL_TOKEN)
        user = None
    elif user is not None and not check_reset_token(user, request.session.get(RESET_SESSION_KEY)):
        user = None

    if user is None:
        return render(request, "registration/password_reset_confirm.html", {"validlink": False})

    form = SetNewPasswordForm(user, request.POST if request.method == "POST" else None)
    if form.is_bound and form.is_valid():
        form.save()
        del request.session[RESET_SESSION_KEY]
        return redirect("password_reset_complete")
    return render(request, "registration/password_reset_confirm.html", {"form": form, "validlink": True})


def password_reset_complete_view(request):
    return render(request, "registration/password_reset_complete.html", {"login_url": reverse("login")})


@require_POST
def guest_login(request):
    """"Continue as guest": browse-only access without an account."""
    if not request.user.is_authenticated:
        login(request, create_guest_user(), backend=BACKEND)
        messages.info(request, _("You are browsing as a guest. Create a free account to unlock everything."))
    return redirect("home")


# ---------- profile CRUD (class-based views) ----------

class ProfileWithLifestyleMixin:
    """The profile form plus the lifestyle form, saved together on one page."""

    model = Profile
    form_class = ProfileForm
    template_name = "accounts/profile_form.html"
    page_title = ""
    success_message = ""

    def get_lifestyle_form(self):
        instance = LifestylePreference.objects.filter(profile=self.object).first() if self.object else None
        data = self.request.POST if self.request.method == "POST" else None
        return LifestyleForm(data, instance=instance)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["pform"] = ctx["form"]
        ctx["lform"] = kwargs.get("lform") or self.get_lifestyle_form()
        ctx["title"] = self.page_title
        return ctx

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        form = self.get_form()
        lform = self.get_lifestyle_form()
        if form.is_valid() and lform.is_valid():
            profile = form.save(commit=False)
            profile.user = request.user
            profile.save()
            lifestyle = lform.save(commit=False)
            lifestyle.profile = profile
            lifestyle.save()
            messages.success(request, self.success_message)
            return redirect("profile_detail", pk=profile.pk)
        return self.render_to_response(self.get_context_data(form=form, lform=lform))


@method_decorator(member_required, name="dispatch")
class ProfileCreateView(ProfileWithLifestyleMixin, CreateView):
    page_title = _lazy("Create your profile")
    success_message = _lazy("Your profile has been created.")

    def dispatch(self, request, *args, **kwargs):
        if hasattr(request.user, "profile"):
            return redirect("profile_edit")
        return super().dispatch(request, *args, **kwargs)

    def get_object(self):
        return None


@method_decorator(member_required, name="dispatch")
class ProfileUpdateView(ProfileWithLifestyleMixin, UpdateView):
    page_title = _lazy("Edit your profile")
    success_message = _lazy("Your profile has been updated.")

    def dispatch(self, request, *args, **kwargs):
        if not hasattr(request.user, "profile"):
            return redirect("profile_create")
        return super().dispatch(request, *args, **kwargs)

    def get_object(self, queryset=None):
        return self.request.user.profile


@method_decorator(member_required, name="dispatch")
class ProfileDeleteView(DeleteView):
    template_name = "accounts/profile_confirm_delete.html"
    success_url = reverse_lazy("home")

    def dispatch(self, request, *args, **kwargs):
        if not hasattr(request.user, "profile"):
            return redirect("home")
        return super().dispatch(request, *args, **kwargs)

    def get_object(self, queryset=None):
        return self.request.user.profile

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, _("Your profile has been deleted."))
        return response


@member_required
def verify_upload(request):
    if not hasattr(request.user, "profile"):
        messages.info(request, _("Create your profile first."))
        return redirect("profile_create")
    profile = request.user.profile
    if profile.is_verified:
        messages.info(request, _("You are already a Verified Student."))
        return redirect("profile_detail", pk=profile.pk)

    latest = profile.verification_documents.first()
    pending = latest is not None and latest.status == "pending"

    if request.method == "POST" and not pending:
        form = VerificationUploadForm(request.POST, request.FILES)
        if form.is_valid():
            doc = form.save(commit=False)
            doc.profile = profile
            doc.save()
            messages.success(request, _("Student ID uploaded. An admin will review it soon."))
            return redirect("profile_detail", pk=profile.pk)
    else:
        form = VerificationUploadForm()

    return render(
        request, "accounts/verify_upload.html", {"form": form, "latest": latest, "pending": pending}
    )


@user_passes_test(lambda u: u.is_superuser)
def private_document(request, pk):
    # Only superusers (the admin panel) can open a student ID
    doc = get_object_or_404(VerificationDocument, pk=pk)
    return FileResponse(doc.student_id.open("rb"))