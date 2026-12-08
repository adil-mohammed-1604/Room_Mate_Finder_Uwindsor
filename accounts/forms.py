# Owner: Nazim Ali Firdous
from django import forms

# Owner: Nazim Ali Firdous
import os
from django import forms
from django.contrib.auth import authenticate, get_user_model, password_validation
from django.utils.translation import gettext_lazy as _

from profiles.models import Profile

from .auth import normalize_email
from .models import LifestylePreference, VerificationDocument

User = get_user_model()


class BootstrapMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = (
                "form-select" if isinstance(field.widget, forms.Select) else "form-control"
            )


def password_field(label, autocomplete, help_text=None):
    return forms.CharField(
        label=label, strip=False, help_text=help_text,
        widget=forms.PasswordInput(attrs={"autocomplete": autocomplete}),
    )


class NewPasswordMixin:
    """Two password boxes that must match and pass the rules in AUTH_PASSWORD_VALIDATORS."""

    password_names = ("password1", "password2")

    def check_new_password(self, user):
        first, second = self.password_names
        p1, p2 = self.cleaned_data.get(first), self.cleaned_data.get(second)
        if p1 and p2 and p1 != p2:
            self.add_error(second, _("The two passwords don't match."))
        elif p1:
            try:
                password_validation.validate_password(p1, user)
            except forms.ValidationError as error:
                self.add_error(first, error)


class SignUpForm(BootstrapMixin, NewPasswordMixin, forms.Form):
    """Sign up with an email and a password."""

    email = forms.EmailField(
        label=_("Email"),
        widget=forms.EmailInput(attrs={"autocomplete": "email", "autofocus": True}),
    )
    password1 = password_field(
        _("Password"), "new-password", password_validation.password_validators_help_text_html()
    )
    password2 = password_field(
        _("Confirm password"), "new-password", _("Enter the same password as before, for verification.")
    )

    def clean_email(self):
        email = normalize_email(self.cleaned_data["email"])
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(_("An account with this email already exists."))
        return email

    def clean(self):
        cleaned = super().clean()
        self.check_new_password(User(email=cleaned.get("email", "")))
        return cleaned

    def save(self):
        return User.objects.create_user(self.cleaned_data["email"], self.cleaned_data["password1"])


class ProfileForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Profile
        fields = ["full_name", "program", "bio", "phone", "budget", "preferred_area", "photo"]
        labels = {
            "full_name": _("Full name"), "program": _("Program"), "bio": _("Bio"),
            "phone": _("Phone"), "budget": _("Budget"), "preferred_area": _("Preferred area"),
            "photo": _("Photo"),
        }
        widgets = {"bio": forms.Textarea(attrs={"rows": 3})}

    def clean_budget(self):
        budget = self.cleaned_data["budget"]
        if budget <= 0:
            raise forms.ValidationError(_("Budget must be greater than 0."))
        return budget

    def clean_photo(self):
        photo = self.cleaned_data.get("photo")
        if photo and hasattr(photo, "size"):
            if photo.size > 2 * 1024 * 1024:
                raise forms.ValidationError(_("Photo too large (max 2 MB)."))
            ext = os.path.splitext(photo.name)[1].lower()
            if ext not in (".jpg", ".jpeg", ".png"):
                raise forms.ValidationError(_("Photo must be a JPG or PNG."))
        return photo


class LifestyleForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = LifestylePreference
        fields = ["sleep_schedule", "cleanliness", "pets", "smoking", "guests_often"]
        labels = {
            "sleep_schedule": _("Sleep schedule"), "cleanliness": _("Cleanliness"),
            "pets": _("Pets"), "smoking": _("Smoking"), "guests_often": _("Guests often"),
        }
        widgets = {"cleanliness": forms.NumberInput(attrs={"min": 1, "max": 5})}

class VerificationUploadForm(forms.ModelForm):
    class Meta:
        model = VerificationDocument
        fields = ["student_id"]
        labels = {"student_id": _("Student ID file")}
        widgets = {"student_id": forms.ClearableFileInput(attrs={"class": "form-control"})}


class LoginForm(BootstrapMixin, forms.Form):
    """Login form: students sign in with their email address and password."""

    email = forms.EmailField(
        label=_("Email"),
        widget=forms.EmailInput(attrs={"autocomplete": "email", "autofocus": True}),
    )
    password = password_field(_("Password"), "current-password")

    error_message = _("Please enter a correct email and password. Both fields may be case-sensitive.")

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        self.user = None
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        email, password = cleaned.get("email"), cleaned.get("password")
        if email and password:
            self.user = authenticate(self.request, email=email, password=password)
            if self.user is None:
                raise forms.ValidationError(self.error_message, code="invalid_login")
        return cleaned


class PasswordResetRequestForm(BootstrapMixin, forms.Form):
    """Forgot-password form (asks for the email address)."""

    email = forms.EmailField(
        label=_("Email"), max_length=254,
        widget=forms.EmailInput(attrs={"autocomplete": "email", "autofocus": True}),
    )


class SetNewPasswordForm(BootstrapMixin, NewPasswordMixin, forms.Form):
    """Choose-a-new-password form shown from the reset email link."""

    password_names = ("new_password1", "new_password2")
    new_password1 = password_field(
        _("New password"), "new-password", password_validation.password_validators_help_text_html()
    )
    new_password2 = password_field(_("Confirm new password"), "new-password")

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        self.check_new_password(self.user)
        return cleaned

    def save(self):
        self.user.set_password(self.cleaned_data["new_password1"])
        self.user.save(update_fields=["password"])
        return self.user
