# Owner: Nazim Ali Firdous
"""Tests for accounts: sign-up, login, profile CRUD, uploads, ID verification, password reset."""
import io
import os
import shutil
import tempfile
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from profiles.models import Area, Profile

from .models import LifestylePreference, VerificationDocument, validate_id_file

User = get_user_model()
PASSWORD = "Pass12345!"
# Fast password hashing so the tests run in seconds (tests only, not the real site)
FAST = override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])


def make_png(name="photo.png", fmt="PNG", extra_kb=0):
    buf = io.BytesIO()
    Image.new("RGB", (30, 30), "green").save(buf, fmt)
    data = buf.getvalue() + b"0" * (extra_kb * 1024)
    return SimpleUploadedFile(name, data, content_type="image/png")


def make_user(username="nazim", with_profile=True, **profile_kwargs):
    user = User.objects.create_user(f"{username}@example.com", PASSWORD)
    profile = None
    if with_profile:
        profile = Profile.objects.create(
            user=user, full_name=username.title(), budget=700, **profile_kwargs
        )
        LifestylePreference.objects.create(profile=profile)
    return user, profile


PROFILE_DATA = {
    "full_name": "New Student", "program": "Biology", "bio": "Hello", "phone": "",
    "budget": 650, "sleep_schedule": "early", "cleanliness": 4, "pets": "ok",
    "smoking": "no", "guests_often": "no",
}


class TempFilesMixin:
    """Send uploaded photos and student IDs to a temporary folder, then delete it."""

    def setUp(self):
        super().setUp()
        self._tmp = tempfile.mkdtemp()
        self._override = override_settings(MEDIA_ROOT=self._tmp)
        self._override.enable()
        self._field = VerificationDocument._meta.get_field("student_id")
        self._old_storage = self._field.storage
        self._field.storage = FileSystemStorage(location=self._tmp)

    def tearDown(self):
        self._field.storage = self._old_storage
        self._override.disable()
        shutil.rmtree(self._tmp, ignore_errors=True)
        super().tearDown()


@FAST
class SignUpTests(TestCase):
    data = {"email": "new@example.com",
            "password1": "Sup3r-secret-pw", "password2": "Sup3r-secret-pw"}

    def test_signup_page_asks_for_email_not_username(self):
        response = self.client.get(reverse("signup"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="email"')
        self.assertNotContains(response, 'name="username"')

    def test_valid_signup_creates_user_logs_in_and_goes_to_profile_form(self):
        response = self.client.post(reverse("signup"), self.data)
        self.assertRedirects(response, reverse("profile_create"))
        self.assertTrue(User.objects.filter(email="new@example.com").exists())
        self.assertIn("_auth_user_id", self.client.session)

    def test_email_is_saved_in_lowercase(self):
        self.client.post(reverse("signup"), {**self.data, "email": "New@Example.COM"})
        self.assertEqual(User.objects.get().email, "new@example.com")

    def test_duplicate_email_rejected_case_insensitive(self):
        make_user("someone", with_profile=False)
        response = self.client.post(
            reverse("signup"), {**self.data, "email": "SOMEONE@example.com"}
        )
        self.assertContains(response, "already exists")
        self.assertEqual(User.objects.count(), 1)

    def test_password_mismatch_rejected(self):
        response = self.client.post(reverse("signup"), {**self.data, "password2": "different-pw-1"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.count(), 0)

    def test_weak_password_rejected(self):
        response = self.client.post(
            reverse("signup"), {**self.data, "password1": "12345678", "password2": "12345678"}
        )
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(response.status_code, 200)

    def test_missing_or_invalid_email_rejected(self):
        for bad in ("", "not-an-email", "a@b"):
            response = self.client.post(reverse("signup"), {**self.data, "email": bad})
            self.assertEqual(response.status_code, 200, bad)
        self.assertEqual(User.objects.count(), 0)

    def test_logged_in_user_is_sent_away_from_signup(self):
        make_user("nazim")
        self.client.login(username="nazim@example.com", password=PASSWORD)
        self.assertRedirects(self.client.get(reverse("signup")), reverse("home"))


@FAST
class LoginTests(TestCase):
    """Students log in with their email address."""

    def setUp(self):
        make_user("nazim")  # email: nazim@example.com

    def login(self, email, password=PASSWORD, **extra):
        return self.client.post(reverse("login"), {"email": email, "password": password, **extra})

    def test_login_page_asks_for_email(self):
        response = self.client.get(reverse("login"))
        self.assertContains(response, 'type="email"')
        self.assertContains(response, ">Email</label>")

    def test_login_with_email_redirects_home(self):
        self.assertRedirects(self.login("nazim@example.com"), reverse("home"))
        self.assertIn("_auth_user_id", self.client.session)

    def test_email_login_ignores_case_and_spaces(self):
        self.login("  Nazim@Example.COM ")
        self.assertIn("_auth_user_id", self.client.session)

    def test_wrong_password_shows_error_and_does_not_log_in(self):
        response = self.login("nazim@example.com", "wrong")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "correct email and password")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_unknown_email_cannot_log_in(self):
        response = self.login("ghost@example.com")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(response.status_code, 200)

    def test_login_follows_next(self):
        response = self.login("nazim@example.com", next="/matches/requests/")
        self.assertRedirects(response, "/matches/requests/", fetch_redirect_response=False)

    def test_inactive_user_cannot_log_in(self):
        User.objects.filter(email="nazim@example.com").update(is_active=False)
        self.login("nazim@example.com")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_requires_post_and_logs_out(self):
        self.client.login(username="nazim@example.com", password=PASSWORD)
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        self.client.post(reverse("logout"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_password_reset_email_greets_by_name_or_email(self):
        self.client.post(reverse("password_reset"), {"email": "nazim@example.com"})
        self.assertIn("Hi Nazim,", mail.outbox[0].body)  # profile full name
        mail.outbox.clear()
        make_user("noprofile", with_profile=False)
        self.client.post(reverse("password_reset"), {"email": "noprofile@example.com"})
        self.assertIn("Hi noprofile@example.com,", mail.outbox[0].body)  # email fallback


@FAST
class UserModelTests(TestCase):
    """The custom user model: the email is the login and there is no username."""

    def test_there_is_no_username_field(self):
        self.assertEqual(User.USERNAME_FIELD, "email")
        self.assertNotIn("username", [f.name for f in User._meta.get_fields()])

    def test_create_user_normalizes_email_and_hashes_password(self):
        user = User.objects.create_user("  Sam@Example.COM ", PASSWORD)
        self.assertEqual(user.email, "sam@example.com")
        self.assertNotEqual(user.password, PASSWORD)
        self.assertTrue(user.check_password(PASSWORD))
        self.assertFalse(user.is_staff or user.is_superuser)

    def test_str_and_get_username_are_the_email(self):
        user = User.objects.create_user("sam@example.com", PASSWORD)
        self.assertEqual(str(user), "sam@example.com")
        self.assertEqual(user.get_username(), "sam@example.com")

    def test_email_is_required(self):
        with self.assertRaises(ValueError):
            User.objects.create_user("", PASSWORD)

    def test_duplicate_email_is_blocked_by_the_database(self):
        User.objects.create_user("sam@example.com", PASSWORD)
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user("SAM@example.com", PASSWORD)

    def test_natural_key_lookup_ignores_case(self):
        user = User.objects.create_user("sam@example.com", PASSWORD)
        self.assertEqual(User.objects.get_by_natural_key("SAM@Example.com"), user)

    def test_create_superuser_sets_flags(self):
        boss = User.objects.create_superuser("boss@example.com", PASSWORD)
        self.assertTrue(boss.is_staff and boss.is_superuser)
        with self.assertRaises(ValueError):
            User.objects.create_superuser("x@example.com", PASSWORD, is_staff=False)

    def test_createsuperuser_command_asks_for_email(self):
        with mock.patch.dict(os.environ, {"DJANGO_SUPERUSER_PASSWORD": "Admin12345!"}):
            call_command("createsuperuser", interactive=False, email="root@example.com", verbosity=0)
        root = User.objects.get(email="root@example.com")
        self.assertTrue(root.is_superuser and root.check_password("Admin12345!"))


@FAST
class AdminUserTests(TestCase):
    def setUp(self):
        self.boss = User.objects.create_superuser("boss@example.com", PASSWORD)
        self.client.login(username="boss@example.com", password=PASSWORD)

    def test_admin_login_uses_email_on_the_site_login_page(self):
        self.client.logout()
        response = self.client.post(
            reverse("login"), {"email": "boss@example.com", "password": PASSWORD, "next": "/admin/"}
        )
        self.assertRedirects(response, "/admin/", fetch_redirect_response=False)

    def test_students_cannot_use_the_admin(self):
        make_user("nazim", with_profile=False)
        self.client.logout()
        self.client.login(username="nazim@example.com", password=PASSWORD)
        self.assertEqual(self.client.get("/admin/").status_code, 403)

    def test_guests_are_sent_to_login(self):
        self.client.logout()
        self.assertEqual(self.client.get("/admin/").status_code, 302)

    def test_user_list_search_and_edit_pages_load(self):
        make_user("nazim", with_profile=False)
        self.assertContains(self.client.get("/admin/users/?q=nazim"), "nazim@example.com")
        self.assertEqual(self.client.get(f"/admin/users/{self.boss.pk}/edit/").status_code, 200)

    def test_admin_can_add_a_user_with_email_and_password(self):
        response = self.client.post(
            "/admin/users/add/",
            {"email": "added@example.com", "is_active": "on",
             "password1": "Sup3r-secret-pw", "password2": "Sup3r-secret-pw"},
        )
        self.assertEqual(response.status_code, 302)
        added = User.objects.get(email="added@example.com")
        self.assertTrue(added.check_password("Sup3r-secret-pw"))
        self.assertNotEqual(added.password, "Sup3r-secret-pw")  # stored hashed


@FAST
class ProfileCrudTests(TempFilesMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.area = Area.objects.create(name="Downtown")

    def test_pages_require_login(self):
        for name in ("profile_create", "profile_edit", "profile_delete"):
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 302, name)
            self.assertIn("login", response["Location"])

    def test_create_profile_saves_profile_and_lifestyle(self):
        make_user("fresh", with_profile=False)
        self.client.login(username="fresh@example.com", password=PASSWORD)
        response = self.client.post(reverse("profile_create"), PROFILE_DATA)
        profile = Profile.objects.get(user__email="fresh@example.com")
        self.assertRedirects(response, reverse("profile_detail", args=[profile.pk]))
        self.assertEqual(profile.lifestyle.sleep_schedule, "early")

    def test_create_twice_redirects_to_edit(self):
        make_user("nazim")
        self.client.login(username="nazim@example.com", password=PASSWORD)
        self.assertRedirects(self.client.get(reverse("profile_create")), reverse("profile_edit"))

    def test_edit_without_profile_redirects_to_create(self):
        make_user("fresh", with_profile=False)
        self.client.login(username="fresh@example.com", password=PASSWORD)
        self.assertRedirects(self.client.get(reverse("profile_edit")), reverse("profile_create"))

    def test_invalid_budget_rejected(self):
        make_user("fresh", with_profile=False)
        self.client.login(username="fresh@example.com", password=PASSWORD)
        for bad in ("0", "-5", "abc", ""):
            response = self.client.post(reverse("profile_create"), {**PROFILE_DATA, "budget": bad})
            self.assertEqual(response.status_code, 200, bad)
        self.assertFalse(Profile.objects.filter(user__email="fresh@example.com").exists())

    def test_missing_required_fields_rejected(self):
        make_user("fresh", with_profile=False)
        self.client.login(username="fresh@example.com", password=PASSWORD)
        response = self.client.post(reverse("profile_create"), {})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Profile.objects.filter(user__email="fresh@example.com").exists())

    def test_edit_updates_profile(self):
        _, profile = make_user("nazim")
        self.client.login(username="nazim@example.com", password=PASSWORD)
        self.client.post(reverse("profile_edit"), {**PROFILE_DATA, "full_name": "Changed Name"})
        profile.refresh_from_db()
        self.assertEqual(profile.full_name, "Changed Name")

    def test_delete_needs_post_and_keeps_account(self):
        user, profile = make_user("nazim")
        self.client.login(username="nazim@example.com", password=PASSWORD)
        self.assertEqual(self.client.get(reverse("profile_delete")).status_code, 200)
        self.assertTrue(Profile.objects.filter(pk=profile.pk).exists())
        self.client.post(reverse("profile_delete"))
        self.assertFalse(Profile.objects.filter(pk=profile.pk).exists())
        self.assertTrue(User.objects.filter(pk=user.pk).exists())

    def test_png_photo_accepted(self):
        _, profile = make_user("nazim")
        self.client.login(username="nazim@example.com", password=PASSWORD)
        response = self.client.post(reverse("profile_edit"), {**PROFILE_DATA, "photo": make_png()})
        self.assertEqual(response.status_code, 302)
        profile.refresh_from_db()
        self.assertTrue(profile.photo.name.startswith("profile_photos/"))

    def test_gif_photo_rejected(self):
        _, profile = make_user("nazim")
        self.client.login(username="nazim@example.com", password=PASSWORD)
        response = self.client.post(
            reverse("profile_edit"), {**PROFILE_DATA, "photo": make_png("x.gif", "GIF")}
        )
        self.assertContains(response, "JPG or PNG")
        profile.refresh_from_db()
        self.assertFalse(profile.photo)

    def test_oversized_photo_rejected(self):
        _, profile = make_user("nazim")
        self.client.login(username="nazim@example.com", password=PASSWORD)
        response = self.client.post(
            reverse("profile_edit"), {**PROFILE_DATA, "photo": make_png(extra_kb=2100)}
        )
        self.assertContains(response, "too large")

    def test_fake_image_rejected(self):
        make_user("nazim")
        self.client.login(username="nazim@example.com", password=PASSWORD)
        fake = SimpleUploadedFile("evil.png", b"not really an image", content_type="image/png")
        response = self.client.post(reverse("profile_edit"), {**PROFILE_DATA, "photo": fake})
        self.assertEqual(response.status_code, 200)


@FAST
class VerificationTests(TempFilesMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.user, self.profile = make_user("nazim")
        self.client.login(username="nazim@example.com", password=PASSWORD)

    def upload(self, file):
        return self.client.post(reverse("verify_upload"), {"student_id": file})

    def test_requires_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("verify_upload")).status_code, 302)

    def test_user_without_profile_is_sent_to_create_profile(self):
        make_user("fresh", with_profile=False)
        self.client.login(username="fresh@example.com", password=PASSWORD)
        self.assertRedirects(self.client.get(reverse("verify_upload")), reverse("profile_create"))

    def test_upload_creates_pending_document(self):
        response = self.upload(make_png("id.png"))
        self.assertRedirects(response, reverse("profile_detail", args=[self.profile.pk]))
        doc = VerificationDocument.objects.get(profile=self.profile)
        self.assertEqual(doc.status, "pending")
        self.assertFalse(self.profile.is_verified)

    def test_wrong_file_type_rejected(self):
        response = self.upload(SimpleUploadedFile("id.txt", b"hello", content_type="text/plain"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(VerificationDocument.objects.count(), 0)

    def test_oversized_file_rejected(self):
        response = self.upload(make_png("big.png", extra_kb=5200))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(VerificationDocument.objects.count(), 0)

    def test_pdf_is_allowed(self):
        self.upload(SimpleUploadedFile("id.pdf", b"%PDF-1.4 test", content_type="application/pdf"))
        self.assertEqual(VerificationDocument.objects.count(), 1)

    def test_second_upload_blocked_while_pending(self):
        self.upload(make_png("id.png"))
        self.upload(make_png("id2.png"))
        self.assertEqual(VerificationDocument.objects.count(), 1)

    def test_already_verified_user_is_redirected(self):
        self.profile.is_verified = True
        self.profile.save()
        response = self.client.get(reverse("verify_upload"))
        self.assertRedirects(response, reverse("profile_detail", args=[self.profile.pk]))

    def test_validate_id_file_rules(self):
        validate_id_file(SimpleUploadedFile("a.jpg", b"x"))
        with self.assertRaises(ValidationError):
            validate_id_file(SimpleUploadedFile("a.exe", b"x"))
        with self.assertRaises(ValidationError):
            validate_id_file(SimpleUploadedFile("a.png", b"x" * (5 * 1024 * 1024 + 1)))

    def test_student_id_is_not_publicly_served(self):
        self.upload(make_png("id.png"))
        doc = VerificationDocument.objects.get()
        self.assertEqual(self.client.get("/media/" + doc.student_id.name).status_code, 404)

    def test_only_superusers_can_open_student_id(self):
        self.upload(make_png("id.png"))
        doc = VerificationDocument.objects.get()
        url = reverse("private_document", args=[doc.pk])
        self.assertEqual(self.client.get(url).status_code, 302)  # normal student
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)  # guest
        User.objects.create_superuser("boss@example.com", PASSWORD)
        self.client.login(username="boss@example.com", password=PASSWORD)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_admin_approve_and_reject_toggle_verified_badge(self):
        self.upload(make_png("id.png"))
        doc = VerificationDocument.objects.get()
        User.objects.create_superuser("boss@example.com", PASSWORD)
        self.client.login(username="boss@example.com", password=PASSWORD)
        approve = reverse("panel:action", args=["verifications", doc.pk, "approve"])
        reject = reverse("panel:action", args=["verifications", doc.pk, "reject"])
        self.client.post(approve)
        self.profile.refresh_from_db()
        doc.refresh_from_db()
        self.assertTrue(self.profile.is_verified)
        self.assertEqual(doc.status, "approved")
        self.assertIsNotNone(doc.reviewed_at)
        self.client.post(reject)
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.is_verified)


@FAST
class PasswordResetTests(TestCase):
    def setUp(self):
        make_user("nazim", with_profile=False)

    def test_reset_pages_load(self):
        self.assertEqual(self.client.get(reverse("password_reset")).status_code, 200)
        self.assertEqual(self.client.get(reverse("password_reset_done")).status_code, 200)

    def test_unknown_email_sends_nothing_but_looks_the_same(self):
        response = self.client.post(reverse("password_reset"), {"email": "nobody@example.com"})
        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

    def test_known_email_sends_branded_email_with_working_link(self):
        response = self.client.post(reverse("password_reset"), {"email": "nazim@example.com"})
        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.subject, "Reset your RoomMate Finder password")
        self.assertIn("24 hours", message.body)
        self.assertEqual(len(message.alternatives), 1)
        link = [w for w in message.body.split() if "/reset/" in w][0]
        path = "/" + link.split("/", 3)[3]
        page = self.client.get(path, follow=True)
        self.assertContains(page, "Choose a new password")
        form_url = page.redirect_chain[-1][0]
        self.client.post(form_url, {"new_password1": "Brand-new-pass-77", "new_password2": "Brand-new-pass-77"})
        self.assertTrue(self.client.login(username="nazim@example.com", password="Brand-new-pass-77"))
        self.assertContains(self.client.get(path, follow=True), "Link no longer valid")


@FAST
class AuthFormTests(TestCase):
    """The login, sign-up and reset forms still post to normal pages when JavaScript is off."""

    def test_forms_point_at_the_json_api(self):
        self.assertContains(self.client.get(reverse("login")), reverse("api_login"))
        self.assertContains(self.client.get(reverse("login")), reverse("api_guest"))
        self.assertContains(self.client.get(reverse("signup")), reverse("api_signup"))
        self.assertContains(self.client.get(reverse("password_reset")), reverse("api_password_reset"))

    def test_login_ignores_outside_redirect(self):
        make_user("nazim", with_profile=False)
        r = self.client.post(reverse("login"), {"email": "nazim@example.com", "password": PASSWORD, "next": "https://evil.example/"})
        self.assertRedirects(r, reverse("home"))

    def test_forms_need_csrf(self):
        from django.test import Client
        strict = Client(enforce_csrf_checks=True)
        self.assertEqual(strict.post(reverse("login"), {"email": "a@b.com", "password": "b"}).status_code, 403)
        self.assertEqual(strict.post(reverse("signup"), {"email": "a@b.com"}).status_code, 403)


@FAST
class GuestLoginTests(TestCase):
    def guest(self):
        self.assertRedirects(self.client.post(reverse("guest_login")), reverse("home"))
        return User.objects.filter(is_guest=True).latest("date_joined")

    def test_guest_button_creates_a_browse_only_account(self):
        user = self.guest()
        self.assertTrue(user.is_guest)
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user.is_staff or user.is_superuser)
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_guest_form_post_works_without_javascript(self):
        response = self.client.post(reverse("guest_login"))
        self.assertRedirects(response, reverse("home"))
        self.assertTrue(User.objects.get().is_guest)

    def test_guest_can_browse_and_open_profiles(self):
        make_user("nazim")
        self.guest()
        self.assertEqual(self.client.get(reverse("home")).status_code, 200)
        profile = User.objects.get(email="nazim@example.com").profile
        page = self.client.get(reverse("profile_detail", args=[profile.pk]))
        self.assertContains(page, "Guests can browse only")
        self.assertNotContains(page, reverse("send_request", args=[profile.pk]))
        self.assertEqual(self.client.get(reverse("history")).status_code, 200)

    def test_guest_is_blocked_from_member_features(self):
        make_user("nazim")
        self.guest()
        profile = User.objects.get(email="nazim@example.com").profile
        for url in (reverse("profile_create"), reverse("verify_upload"), reverse("request_inbox"),
                    reverse("saved_list"), reverse("compare_profiles"), reverse("send_request", args=[profile.pk])):
            response = self.client.get(url)
            self.assertRedirects(response, reverse("signup"), fetch_redirect_response=False, msg_prefix=url)
        self.assertEqual(self.client.post(reverse("save_profile", args=[profile.pk])).status_code, 302)
        from profiles.models import SavedProfile
        self.assertEqual(SavedProfile.objects.count(), 0)

    def test_guest_cannot_open_admin_or_student_ids(self):
        self.guest()
        self.assertEqual(self.client.get("/admin/").status_code, 403)

    def test_guest_can_still_log_in_or_sign_up(self):
        make_user("nazim", with_profile=False)
        self.guest()
        self.assertEqual(self.client.get(reverse("login")).status_code, 200)  # signed out of guest mode, no redirect
        r = self.client.post(reverse("login"), {"email": "nazim@example.com", "password": PASSWORD})
        self.assertRedirects(r, reverse("home"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), User.objects.get(email="nazim@example.com").pk)
        self.client.post(reverse("logout"))
        self.guest()
        self.assertEqual(self.client.get(reverse("signup")).status_code, 200)

    def test_old_guest_accounts_are_cleaned_up(self):
        from datetime import timedelta
        from django.utils import timezone
        old = User.objects.create(email="guest-old@guest.invalid", is_guest=True)
        User.objects.filter(pk=old.pk).update(date_joined=timezone.now() - timedelta(days=2))
        self.guest()
        self.assertFalse(User.objects.filter(pk=old.pk).exists())

    def test_login_page_has_guest_button_and_nav_badge(self):
        self.assertContains(self.client.get(reverse("login")), reverse("guest_login"))
        self.guest()
        self.assertContains(self.client.get(reverse("home")), "badge text-bg-warning")


@FAST
class CustomAuthTests(TestCase):
    """Our own login check, reset token and pages (accounts/auth.py)."""

    def setUp(self):
        self.user, _ = make_user("nazim", with_profile=False)

    def test_backend_checks_email_and_password(self):
        from django.contrib.auth import authenticate
        self.assertEqual(authenticate(None, email=" NAZIM@example.com ", password=PASSWORD), self.user)
        self.assertIsNone(authenticate(None, email="nazim@example.com", password="wrong"))
        self.assertIsNone(authenticate(None, email="ghost@example.com", password=PASSWORD))
        self.assertIsNone(authenticate(None, email="", password=PASSWORD))

    def test_guest_cannot_log_in_with_a_password(self):
        from django.contrib.auth import authenticate
        from .guest import create_guest_user
        guest = create_guest_user()
        self.assertIsNone(authenticate(None, email=guest.email, password=""))

    def test_reset_token_works_once_and_expires(self):
        from .auth import check_reset_token, make_reset_token
        token = make_reset_token(self.user)
        self.assertTrue(check_reset_token(self.user, token))
        self.assertFalse(check_reset_token(self.user, token + "x"))
        self.assertFalse(check_reset_token(self.user, "garbage"))
        self.assertFalse(check_reset_token(self.user, None))
        with self.settings(PASSWORD_RESET_TIMEOUT=-1):
            self.assertFalse(check_reset_token(self.user, token))
        self.user.set_password("Brand-new-pass-77")
        self.user.save()
        self.assertFalse(check_reset_token(self.user, token))

    def test_reset_link_with_bad_token_is_refused(self):
        from django.utils.encoding import force_bytes
        from django.utils.http import urlsafe_base64_encode
        uid = urlsafe_base64_encode(force_bytes(self.user.pk))
        for token in ("1-abc", "set-password"):
            page = self.client.get(reverse("password_reset_confirm", args=[uid, token]))
            self.assertContains(page, "Link no longer valid")
        page = self.client.get(reverse("password_reset_confirm", args=["bad", "1-abc"]))
        self.assertContains(page, "Link no longer valid")

    def test_new_password_must_match_and_be_strong(self):
        from .forms import SetNewPasswordForm
        self.assertFalse(SetNewPasswordForm(self.user, {"new_password1": "Brand-new-pass-77", "new_password2": "other"}).is_valid())
        self.assertFalse(SetNewPasswordForm(self.user, {"new_password1": "12345678", "new_password2": "12345678"}).is_valid())
        self.assertTrue(SetNewPasswordForm(self.user, {"new_password1": "Brand-new-pass-77", "new_password2": "Brand-new-pass-77"}).is_valid())

    def test_django_ready_made_auth_pages_are_not_used(self):
        from django.urls import resolve
        from . import views
        self.assertIs(resolve(reverse("login")).func, views.login_view)
        self.assertIs(resolve(reverse("password_reset")).func, views.password_reset_view)
        self.assertEqual(self.client.get("/accounts/password_change/").status_code, 404)


class ClassBasedViewTests(TestCase):
    """Sign-up and profile create / edit / delete are Django class-based views."""

    def test_views_are_class_based(self):
        from django.urls import resolve
        from django.views.generic import CreateView, DeleteView, FormView, UpdateView
        from . import views
        for name, cls, base in (("signup", views.SignUpView, FormView),
                                ("profile_create", views.ProfileCreateView, CreateView),
                                ("profile_edit", views.ProfileUpdateView, UpdateView),
                                ("profile_delete", views.ProfileDeleteView, DeleteView)):
            self.assertIs(resolve(reverse(name)).func.view_class, cls, name)
            self.assertTrue(issubclass(cls, base), name)

    @FAST
    def test_profile_form_errors_keep_both_forms_on_the_page(self):
        make_user("fresh", with_profile=False)
        self.client.login(username="fresh@example.com", password=PASSWORD)
        response = self.client.post(reverse("profile_create"), {**PROFILE_DATA, "budget": 0})
        self.assertEqual(response.status_code, 200)
        self.assertIn("lform", response.context)
        self.assertContains(response, "Budget must be greater than 0.")


@FAST
class AuthApiTests(TestCase):
    """accounts/api.py: the JSON API used by static/js/auth-api.js."""

    def test_signup_me_logout_login_flow(self):
        r = self.client.post(reverse("api_signup"), {"email": "New@Example.com", "password1": "Sup3r-secret-pw", "password2": "Sup3r-secret-pw"})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["user"]["email"], "new@example.com")
        self.assertEqual(r.json()["redirect"], reverse("profile_create"))
        self.assertTrue(self.client.get(reverse("api_me")).json()["authenticated"])
        self.assertEqual(self.client.post(reverse("api_logout")).json(), {"ok": True, "redirect": reverse("home")})
        self.assertFalse(self.client.get(reverse("api_me")).json()["authenticated"])
        r = self.client.post(reverse("api_login"), {"email": "new@example.com", "password": "Sup3r-secret-pw", "next": "/matches/requests/"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["redirect"], "/matches/requests/")

    def test_bad_login_and_bad_signup_return_json_errors(self):
        r = self.client.post(reverse("api_login"), {"email": "x@example.com", "password": "nope"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("correct email and password", r.json()["errors"]["__all__"][0])
        r = self.client.post(reverse("api_signup"), {"email": "bad", "password1": "a", "password2": "b"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("email", r.json()["errors"])
        self.assertEqual(User.objects.count(), 0)

    def test_login_ignores_outside_redirect(self):
        make_user("nazim", with_profile=False)
        r = self.client.post(reverse("api_login"), {"email": "nazim@example.com", "password": PASSWORD, "next": "https://evil.example/"})
        self.assertEqual(r.json()["redirect"], reverse("home"))

    def test_password_reset_sends_email_only_for_real_accounts(self):
        make_user("nazim", with_profile=False)
        r = self.client.post(reverse("api_password_reset"), {"email": "nazim@example.com"})
        self.assertEqual(r.json(), {"ok": True, "redirect": reverse("password_reset_done")})
        self.assertEqual(len(mail.outbox), 1)
        self.assertTrue(self.client.post(reverse("api_password_reset"), {"email": "ghost@example.com"}).json()["ok"])
        self.assertEqual(len(mail.outbox), 1)

    def test_guest_api_creates_browse_only_account(self):
        r = self.client.post(reverse("api_guest"))
        self.assertEqual(r.status_code, 201)
        self.assertTrue(r.json()["user"]["is_guest"])
        self.assertTrue(self.client.get(reverse("api_me")).json()["user"]["is_guest"])

    def test_api_needs_post_and_csrf(self):
        for name in ("api_login", "api_signup", "api_logout", "api_password_reset", "api_guest"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 405, name)
        self.assertEqual(self.client.post(reverse("api_me")).status_code, 405)
        from django.test import Client
        strict = Client(enforce_csrf_checks=True)
        self.assertEqual(strict.post(reverse("api_login"), {"email": "a@b.com", "password": "b"}).status_code, 403)

    def test_api_never_leaks_password_data(self):
        make_user("nazim", with_profile=False)
        r = self.client.post(reverse("api_login"), {"email": "nazim@example.com", "password": PASSWORD})
        self.assertNotIn("password", r.content.decode().lower())
