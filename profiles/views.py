# Owner: Mohammed Adil
import csv

from django.conf import settings
from django.contrib import messages
from accounts.guest import member_required
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST
from django.views.generic import DetailView, ListView

from matches.models import RoommateRequest

from roommate_finder.csv_utils import safe_cell

from .completeness import profile_completeness
from .forms import CompareForm, SearchForm
from .matching import compatibility_score, score_breakdown
from .models import Profile, SavedProfile

GUEST_LIMIT = 6


def _my_profile(user):
    # Safe lookup: returns None for guests or users without a profile
    return getattr(user, "profile", None) if user.is_authenticated else None


def landing(request):
    """Project landing page shown first at "/": what the app is, how it was built, and how to try it."""
    return render(request, "landing.html", {
        "demo_account": getattr(settings, "DEMO_ACCOUNT", None),
        "repo_url": getattr(settings, "REPO_URL", ""),
    })


class HomeView(ListView):
    model = Profile
    template_name = "home.html"
    context_object_name = "profiles"

    def get_paginate_by(self, queryset):
        return 9 if self.request.user.is_authenticated else None

    def get_queryset(self):
        user = self.request.user
        self.search_form = SearchForm(self.request.GET)
        sort = self.search_form.sort_order
        qs = Profile.objects.select_related("user", "preferred_area", "lifestyle")
        if user.is_authenticated:
            qs = qs.exclude(user=user)
        qs = self.search_form.filter(qs)

        if not user.is_authenticated:
            return qs[:GUEST_LIMIT]

        # Logged in: attach a score to each profile and rank by it
        profiles = list(qs)
        mine = _my_profile(user)
        for p in profiles:
            p.score = compatibility_score(mine, p) if mine else None
        if mine and sort == "match":
            profiles.sort(key=lambda p: (-p.score, not p.is_verified))
        return profiles

    def _completeness(self):
        mine = _my_profile(self.request.user)
        return profile_completeness(mine) if mine else None

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        params = self.request.GET.copy()
        params.pop("page", None)
        ctx.update(
            {
                "search_form": self.search_form,
                "q": self.search_form.value("q"),
                "querystring": params.urlencode(),
                "has_profile": _my_profile(self.request.user) is not None,
                "completeness": self._completeness(),
            }
        )
        return ctx


class ProfileDetailView(DetailView):
    model = Profile
    template_name = "profiles/profile_detail.html"
    context_object_name = "profile"

    def get_queryset(self):
        return Profile.objects.select_related("user", "preferred_area", "lifestyle")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        me = self.request.user
        other = self.object.user
        existing = None
        can_see_contact = False
        score = None
        breakdown = None
        is_saved = False
        if me.is_authenticated and me != other:
            existing = RoommateRequest.objects.filter(
                Q(sender=me, receiver=other) | Q(sender=other, receiver=me),
                status__in=["pending", "accepted"],
            ).first()
            can_see_contact = bool(existing and existing.status == "accepted")
            mine = _my_profile(me)
            if mine:
                breakdown = score_breakdown(mine, self.object)
                score = breakdown["score"]
            is_saved = SavedProfile.objects.filter(user=me, profile=self.object).exists()
        is_own = me.is_authenticated and me == other
        ctx.update(
            {
                "breakdown": breakdown,
                "completeness": profile_completeness(self.object) if is_own else None,
                "existing_request": existing,
                "can_see_contact": can_see_contact,
                "is_own_profile": me.is_authenticated and me == other,
                "score": score,
                "is_saved": is_saved,
            }
        )
        return ctx


def _back(request, fallback_pk):
    nxt = request.POST.get("next", "")
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
        return redirect(nxt)
    return redirect("profile_detail", pk=fallback_pk)


@member_required
@require_POST
def save_profile(request, pk):
    profile = get_object_or_404(Profile, pk=pk)
    if profile.user_id == request.user.id:
        messages.error(request, _("You can't save your own profile."))
    else:
        _saved, created = SavedProfile.objects.get_or_create(user=request.user, profile=profile)
        messages.success(
            request, _("Added to your shortlist.") if created else _("Already in your shortlist.")
        )
    return _back(request, pk)


@member_required
@require_POST
def unsave_profile(request, pk):
    SavedProfile.objects.filter(user=request.user, profile_id=pk).delete()
    messages.success(request, _("Removed from your shortlist."))
    return _back(request, pk)


@member_required
def saved_list(request):
    saved = SavedProfile.objects.filter(user=request.user).select_related(
        "profile__user", "profile__preferred_area", "profile__lifestyle"
    )
    mine = _my_profile(request.user)
    for s in saved:
        s.score = compatibility_score(mine, s.profile) if mine else None
    return render(request, "profiles/saved_list.html", {"saved": saved})


def _csv_response(filename):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@member_required
def saved_export(request):
    """Download the shortlist as a CSV file (no contact details are included)."""
    saved = SavedProfile.objects.filter(user=request.user).select_related(
        "profile__preferred_area", "profile__lifestyle"
    )
    mine = _my_profile(request.user)
    response = _csv_response("shortlist.csv")
    writer = csv.writer(response)
    writer.writerow([_("Name"), _("Program"), _("Budget (CAD/month)"), _("Area"), _("Verified"), _("Match %"), _("Saved on")])
    for s in saved:
        p = s.profile
        writer.writerow([
            safe_cell(p.full_name), safe_cell(p.program), p.budget,
            safe_cell(p.preferred_area or ""), _("Yes") if p.is_verified else _("No"),
            compatibility_score(mine, p) if mine else "", s.saved_at.strftime("%Y-%m-%d"),
        ])
    return response


@member_required
def compare_profiles(request):
    """Side-by-side table of exactly two profiles, chosen with ?ids=1&ids=2."""
    form = CompareForm(request.GET)
    if not form.is_valid():
        messages.info(request, form.errors["ids"][0])
        return redirect("saved_list")
    profiles = form.get_profiles()
    mine = _my_profile(request.user)

    def life(p, method):
        lifestyle = getattr(p, "lifestyle", None)
        return getattr(lifestyle, method)() if lifestyle else "—"

    def row(label, getter):
        values = [getter(p) for p in profiles]
        return {"label": label, "values": values, "same": values[0] == values[1]}

    rows = [
        row(_("Match with you"), lambda p: f"{compatibility_score(mine, p)}%" if mine and p.pk != mine.pk else "—"),
        row(_("Verified"), lambda p: _("Yes") if p.is_verified else _("No")),
        row(_("Program"), lambda p: p.program or "—"),
        row(_("Budget"), lambda p: _("$%(amount)s/month") % {"amount": p.budget}),
        row(_("Preferred area"), lambda p: str(p.preferred_area) if p.preferred_area else _("Any")),
        row(_("Sleep schedule"), lambda p: life(p, "get_sleep_schedule_display")),
        row(_("Cleanliness"), lambda p: f"{p.lifestyle.cleanliness}/5" if getattr(p, "lifestyle", None) else "—"),
        row(_("Pets"), lambda p: life(p, "get_pets_display")),
        row(_("Smoking"), lambda p: life(p, "get_smoking_display")),
        row(_("Guests often"), lambda p: life(p, "get_guests_often_display")),
    ]
    return render(request, "profiles/compare.html", {"profiles": profiles, "rows": rows})
