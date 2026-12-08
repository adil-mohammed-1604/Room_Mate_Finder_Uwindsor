# Owner: Nazim Ali Firdous
from django.urls import path

from . import api, views

urlpatterns = [
    # Our own login, logout, sign-up and password reset pages (see accounts/auth.py and views.py)
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("signup/", views.SignUpView.as_view(), name="signup"),
    path("password_reset/", views.password_reset_view, name="password_reset"),
    path("password_reset/done/", views.password_reset_done_view, name="password_reset_done"),
    path("reset/<uidb64>/<token>/", views.password_reset_confirm_view, name="password_reset_confirm"),
    path("reset/done/", views.password_reset_complete_view, name="password_reset_complete"),
    # JSON API, called with fetch() by static/js/auth-api.js (see accounts/api.py)
    path("api/login/", api.api_login, name="api_login"),
    path("api/signup/", api.api_signup, name="api_signup"),
    path("api/logout/", api.api_logout, name="api_logout"),
    path("api/password-reset/", api.api_password_reset, name="api_password_reset"),
    path("api/guest/", api.api_guest, name="api_guest"),
    path("api/me/", api.api_me, name="api_me"),
    path("guest/", views.guest_login, name="guest_login"),
    path("profile/create/", views.ProfileCreateView.as_view(), name="profile_create"),
    path("profile/edit/", views.ProfileUpdateView.as_view(), name="profile_edit"),
    path("profile/delete/", views.ProfileDeleteView.as_view(), name="profile_delete"),
    path("verify/", views.verify_upload, name="verify_upload"),
    path("documents/<int:pk>/", views.private_document, name="private_document"),
]
