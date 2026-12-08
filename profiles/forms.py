# Owner: Mohammed Adil
"""Forms for browsing profiles: the search bar and the compare picker."""
from django import forms
from django.db.models import Q
from django.http import Http404
from django.utils.translation import gettext_lazy as _

from accounts.models import LifestylePreference

from .models import Area, Profile

# Inclusive (min, max) monthly budget ranges
BUDGET_RANGES = {
    "under_600": (0, 599),
    "600_900": (600, 900),
    "900_1200": (901, 1200),
    "over_1200": (1201, None),
}
BUDGET_CHOICES = [
    ("under_600", _("Under $600")),
    ("600_900", "$600 - $900"),
    ("900_1200", "$900 - $1,200"),
    ("over_1200", _("Over $1,200")),
]
SORT_CHOICES = [
    ("match", _("Best match")),
    ("budget_low", _("Budget: low to high")),
    ("budget_high", _("Budget: high to low")),
    ("newest", _("Newest first")),
]
SORT_ORDER = {
    "match": ("-is_verified", "-created_at"),
    "budget_low": ("budget", "-is_verified"),
    "budget_high": ("-budget", "-is_verified"),
    "newest": ("-created_at",),
}


class SearchForm(forms.Form):
    """The search bar on the browse page: keywords plus dropdowns of predefined options.

    Sent with GET. A field with a value it doesn't know is simply ignored, so a bad
    link never causes an error page.
    """

    q = forms.CharField(
        required=False, max_length=100, label=_("Keywords"),
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": _("Search keywords...")}),
    )
    budget = forms.ChoiceField(
        required=False, label=_("Budget"), choices=[("", _("Budget"))] + BUDGET_CHOICES,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    lifestyle = forms.ChoiceField(
        required=False, label=_("Lifestyle"), choices=[("", _("Lifestyle"))] + list(LifestylePreference.SLEEP),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    area = forms.ChoiceField(
        required=False, label=_("Area"),
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    sort = forms.ChoiceField(
        required=False, label=_("Sort by"), choices=SORT_CHOICES,
        widget=forms.Select(attrs={"class": "form-select", "aria-label": _("Sort by")}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Areas come from the database, so the list is built when the form is made
        self.fields["area"].choices = [("", _("Area"))] + [(str(a.pk), a.name) for a in Area.objects.all()]
        self.is_valid()  # fills cleaned_data with every field that has a usable value

    def value(self, name):
        """The cleaned value of one field, or "" if it was empty or not valid."""
        return self.cleaned_data.get(name) or ""

    def filter(self, queryset):
        """Applies the keyword search, dropdown filters and sort order to a Profile queryset."""
        q = self.value("q").strip()
        if q:
            queryset = queryset.filter(
                Q(full_name__icontains=q) | Q(program__icontains=q) | Q(bio__icontains=q)
            )
        budget = self.value("budget")
        if budget:
            low, high = BUDGET_RANGES[budget]
            queryset = queryset.filter(budget__gte=low)
            if high is not None:
                queryset = queryset.filter(budget__lte=high)
        if self.value("lifestyle"):
            queryset = queryset.filter(lifestyle__sleep_schedule=self.value("lifestyle"))
        if self.value("area"):
            queryset = queryset.filter(preferred_area_id=int(self.value("area")))
        return queryset.order_by(*SORT_ORDER[self.sort_order])

    @property
    def sort_order(self):
        return self.value("sort") or "match"


class ProfileIdsField(forms.Field):
    """Profile ids from the shortlist checkboxes. Non-numbers and repeats are dropped."""

    widget = forms.CheckboxSelectMultiple

    def to_python(self, value):
        ids = []
        for raw in value or []:
            raw = str(raw)
            if raw.isdigit() and len(raw) <= 9 and int(raw) not in ids:
                ids.append(int(raw))
        return ids


class CompareForm(forms.Form):
    """Picks exactly two profiles from the shortlist to compare side by side (?ids=1&ids=2)."""

    ids = ProfileIdsField(required=False, label=_("Profiles to compare"))

    def clean_ids(self):
        ids = self.cleaned_data["ids"]
        if len(ids) != 2:
            raise forms.ValidationError(_("Pick exactly two profiles from your shortlist to compare."), code="count")
        return ids

    def get_profiles(self):
        """The two chosen profiles, in the order they were picked. 404 if one doesn't exist."""
        ids = self.cleaned_data["ids"]
        found = {
            p.pk: p
            for p in Profile.objects.select_related("user", "preferred_area", "lifestyle").filter(pk__in=ids)
        }
        if len(found) != 2:
            raise Http404("Profile not found")
        return [found[i] for i in ids]
