# Owner: Alyan Khowaja
from django import forms
from django.utils.translation import gettext_lazy as _

from .models import ContactMessage, NewsletterSubscriber, RoommateRequest


class RoommateRequestForm(forms.ModelForm):
    class Meta:
        model = RoommateRequest
        fields = ["message"]
        labels = {"message": _("Message")}
        widgets = {
            "message": forms.Textarea(
                attrs={"rows": 4, "class": "form-control",
                       "placeholder": _("Introduce yourself (optional)")}
            )
        }
class ContactForm(forms.ModelForm):
    class Meta:
        model = ContactMessage
        fields = ["name", "email", "subject", "message"]
        labels = {"name": _("Name"), "email": _("Email"), "subject": _("Subject"), "message": _("Message")}
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "subject": forms.TextInput(attrs={"class": "form-control"}),
            "message": forms.Textarea(attrs={"class": "form-control", "rows": 5}),
        }

    def clean_message(self):
        message = self.cleaned_data["message"].strip()
        if len(message) < 10:
            raise forms.ValidationError(_("Please write at least 10 characters."))
        return message


class NewsletterForm(forms.ModelForm):
    """The one-field newsletter sign-up in the footer."""

    class Meta:
        model = NewsletterSubscriber
        fields = ["email"]
        labels = {"email": _("Email address")}
        widgets = {
            "email": forms.EmailInput(attrs={
                "class": "form-control form-control-sm", "placeholder": _("you@uwindsor.ca"), "autocomplete": "email",
            })
        }

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def validate_unique(self):
        pass  # signing up twice is fine: the view just keeps the first sign-up

    def save(self, commit=True):
        subscriber, _created = NewsletterSubscriber.objects.get_or_create(email=self.cleaned_data["email"])
        return subscriber
