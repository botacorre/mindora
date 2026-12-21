from datetime import timedelta
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from .models import CareAppointment, CareConnection, QualificationDocument, WeeklyCheckIn
from .views import week_monday


User = get_user_model()


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.PBKDF2PasswordHasher"])
class SpecialistFlowTests(TestCase):
    def setUp(self):
        self.member = User.objects.create_user("test-member")
        self.admin = User.objects.create_superuser("test-admin")
        self.worker_browser = Client()
        self.worker_browser.force_login(self.member)
        self.admin_browser = Client()
        self.admin_browser.force_login(self.admin)
        self.psychologist = User.objects.create_user("test-psychologist", first_name="Test", last_name="Psychologist")
        self.psychologist.profile.role = "psychologist"
        self.psychologist.profile.credential_verified = True
        self.psychologist.profile.priority_requested = True
        self.psychologist.profile.save()
        self.psych_browser = Client()
        self.psych_browser.force_login(self.psychologist)

    def assign(self):
        self.admin_browser.post(reverse("admin_review_psychologist", args=[self.psychologist.pk]), {"action": "assign_priority"})

    def test_registration_requires_policy_and_stores_hashed_password(self):
        payload = {"account_type": "priority", "full_name": "First Tester", "email": "tester@example.test",
                   "phone": "+77001234567", "password1": "Testing&pass041", "password2": "Testing&pass041"}
        signup = reverse("signup")
        browser = Client()
        self.assertContains(browser.post(signup, payload), reverse("privacy"))
        self.assertFalse(User.objects.filter(email=payload["email"]).exists())
        self.assertRedirects(browser.post(signup, {**payload, "privacy_accepted": "on"}), reverse("psychologist_pending"))
        user = User.objects.get(email=payload["email"])
        self.assertTrue(user.check_password(payload["password1"]))
        self.assertNotEqual(user.password, payload["password1"])
        self.assertTrue(user.profile.priority_requested)
        self.assertIsNotNone(user.profile.privacy_accepted_at)
        self.assertIsNone(user.profile.research_consent_at)
        self.assertFalse(user.profile.priority_assigned)
        browser.post(reverse("logout"))
        self.assertRedirects(browser.post(reverse("login"), {"username": payload["email"], "password": payload["password1"]}), reverse("psychologist_pending"))

    def test_photos_and_certificate_access_follow_verification(self):
        profile_url = reverse("professional_profile")
        photo = BytesIO()
        Image.new("RGB", (50, 40), "white").save(photo, "PNG")
        self.assertRedirects(self.psych_browser.post(profile_url, {
            "action": "save", "full_name": "Test Psychologist", "email": "example@example.test",
            "phone": "+77001112233", "publish_email": "on", "experience_years": 8,
            "qualification_summary": "Training in occupational wellbeing",
            "photo": SimpleUploadedFile("profile.png", photo.getvalue(), content_type="image/png"),
        }), profile_url)
        self.psychologist.profile.refresh_from_db()
        self.assertFalse(self.psychologist.profile.credential_verified)
        img = reverse("professional_photo", args=[self.psychologist.profile.pk])
        self.assertEqual(self.worker_browser.get(img).status_code, 404)
        self.assertEqual(self.psych_browser.get(img).headers["Content-Type"], "image/jpeg")
        self.assertContains(self.psych_browser.post(profile_url, {
            "action": "upload", "title": "Invalid", "document": SimpleUploadedFile("bad.png", b"<svg></svg>"),
        }), "Загрузите корректное фото")
        self.assertRedirects(self.psych_browser.post(profile_url, {
            "action": "upload", "title": "Training certificate",
            "document": SimpleUploadedFile("certificate.png", photo.getvalue()),
        }), profile_url)
        cert = QualificationDocument.objects.get()
        download = reverse("qualification_download", args=[cert.pk])
        self.assertEqual(self.worker_browser.get(download).status_code, 404)
        self.assertIn("attachment", self.admin_browser.get(download).headers["Content-Disposition"])
        review = reverse("admin_review_psychologist", args=[self.psychologist.pk])
        signature = self.admin_browser.get(review).context["review_signature"]
        self.admin_browser.post(review, {"action": "verify", "review_signature": signature})
        directory = self.worker_browser.get(reverse("psychologist_directory"))
        self.assertContains(directory, "Training in occupational wellbeing")
        self.assertContains(directory, "example@example.test")
        self.assertNotContains(directory, "+77001112233")
        self.assertNotContains(directory, download)
        self.assertEqual(self.worker_browser.get(img).status_code, 200)
        self.assertRedirects(self.psych_browser.post(profile_url, {
            "action": "save", "full_name": "Test Psychologist", "email": "example@example.test",
            "phone": "+77001112233", "experience_years": 9,
            "qualification_summary": "Training in occupational wellbeing",
        }), profile_url)
        self.psychologist.profile.refresh_from_db()
        self.assertTrue(self.psychologist.profile.credential_verified)

    def test_priority_letter_and_consent_limit_specialist_access_to_one_version(self):
        self.assign()
        latest = WeeklyCheckIn.objects.create(user=self.member, week_start=week_monday(), stress=5)
        WeeklyCheckIn.objects.create(user=self.member, week_start=week_monday()-timedelta(days=7), stress=4)
        dashboard = self.worker_browser.get(reverse("dashboard"))
        self.assertContains(dashboard, "support_letter_title")
        self.assertContains(dashboard, "?practice=grounding")
        self.assertFalse(CareConnection.objects.exists())
        priority = reverse("priority_request")
        fields = {"specialist": self.psychologist.pk, "share_latest": "on", "checkin_version": latest.updated_at.isoformat()}
        self.worker_browser.post(priority, fields)
        self.assertFalse(CareConnection.objects.exists())
        self.worker_browser.post(priority, {**fields, "approve_request": "on"})
        connection = CareConnection.objects.get()
        self.assertContains(self.psych_browser.get(reverse("psychologist_home")), "priority_mark")
        self.psych_browser.post(reverse("connection_action", args=[connection.pk]), {"action": "accept"})
        history = reverse("psychologist_client", args=[connection.pk])
        self.assertEqual([row.pk for row in self.psych_browser.get(history).context["checkins"]], [latest.pk])
        latest.stress = 3
        latest.save()
        self.assertEqual(self.psych_browser.get(history).context["checkins"], [])
        self.worker_browser.post(reverse("stop_sharing_checkins", args=[connection.pk]))
        self.assertEqual(self.worker_browser.get(reverse("conversation", args=[connection.pk])).status_code, 200)

    def test_request_without_ratings_and_private_video_or_in_person_appointments(self):
        self.assign()
        priority = reverse("priority_request")
        self.worker_browser.post(priority, {"specialist": self.psychologist.pk, "approve_request": "on"})
        connection = CareConnection.objects.get()
        self.assertFalse(connection.checkin_sharing_consent)
        self.psych_browser.post(reverse("connection_action", args=[connection.pk]), {"action": "accept"})
        target = reverse("appointments", args=[connection.pk])
        self.assertEqual(self.admin_browser.get(target).status_code, 404)
        form_prefix = {"action": "propose", "request_version": connection.requested_at.isoformat()}
        tomorrow = (timezone.localtime() + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
        self.psych_browser.post(target, {**form_prefix, "mode": "video", "starts_at": tomorrow, "video_url": "https://example.test/abc-defg-hij"})
        self.assertFalse(CareAppointment.objects.exists())
        link = "https://meet.google.com/abc-defg-hij"
        self.assertRedirects(self.psych_browser.post(target, {
            **form_prefix, "mode": "video", "starts_at": tomorrow, "video_url": link,
        }), target)
        item = CareAppointment.objects.get()
        self.assertNotContains(self.worker_browser.get(target), link)
        self.worker_browser.post(target, {**form_prefix, "action": "accept", "appointment": item.pk})
        self.assertContains(self.worker_browser.get(target), link)
        later = (timezone.localtime() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
        self.psych_browser.post(target, {**form_prefix, "starts_at": later, "mode": "in_person", "location": "Office 12"})
        self.assertTrue(CareAppointment.objects.filter(mode="in_person").exists())
        self.worker_browser.post(reverse("revoke_connection", args=[connection.pk]))
        self.assertEqual(self.worker_browser.get(target).status_code, 404)
