from datetime import timedelta

from django.contrib.auth.models import Permission, User
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import CareConnection, JournalEntry, WeeklyCheckIn
from .views import week_monday


def account(username, **fields):
    return User.objects.create(username=username, **fields)


def specialist(username):
    user = account(username)
    user.profile.role = "psychologist"
    user.profile.credential_verified = True
    user.profile.save()
    return user


class ResearchTests(TestCase):
    def setUp(self):
        self.worker = account("demoworker")
        self.reader = account("demoresearcher", is_staff=True)
        self.reader.user_permissions.add(Permission.objects.get(codename="view_research_insights"))
        self.previous_week = week_monday() - timedelta(weeks=1)
        self.report = reverse("research_insights")

    @override_settings(RESEARCH_COLLECTION_ENABLED=False)
    def test_live_report_and_legacy_demo_redirect_are_restricted(self):
        self.assertEqual(self.client.get(self.report).status_code, 302)
        self.client.force_login(self.worker)
        self.assertEqual(self.client.get(self.report).status_code, 403)
        self.client.post(reverse("research_consent"), {"action": "join"})
        self.worker.profile.refresh_from_db()
        self.assertIsNone(self.worker.profile.research_consent_at)
        self.client.force_login(account("staff-without-permission", is_staff=True))
        self.assertEqual(self.client.get(reverse("research_demo")).status_code, 403)
        self.client.force_login(self.reader)
        self.assertContains(self.client.get(self.report), 'data-i18n="research_disabled"')
        self.assertRedirects(self.client.get(reverse("research_demo")), self.report)
        report = self.client.get(self.report)
        self.assertNotContains(report, 'data-i18n="research_demo_note"')
        self.assertEqual(len(report.context["rows"]), 8)
        self.assertEqual(report.context["saved_count"], 0)
        self.assertIn("no-store", report.headers["Cache-Control"])
        self.assertEqual(WeeklyCheckIn.objects.count(), 0)

    @override_settings(RESEARCH_COLLECTION_ENABLED=True)
    def test_counts_and_suppression_follow_consent(self):
        for index in range(10):
            member = account(f"volunteer-{index}")
            member.profile.research_consent_at = timezone.now() - timedelta(days=14)
            member.profile.save()
            WeeklyCheckIn.objects.create(
                user=member, week_start=self.previous_week,
                exhaustion=4 if index < 5 else 3,
                detachment=5 if index < 4 else 3,
                efficacy=None if index == 0 else 2,
            )
        WeeklyCheckIn.objects.create(user=self.worker, week_start=self.previous_week, exhaustion=5)
        self.client.force_login(self.reader)
        response = self.client.get(self.report)
        exhaustion, detachment, efficacy = response.context["rows"][1]["cells"]
        self.assertEqual((exhaustion["percent"], exhaustion["percent_end"]), (50, 60))
        self.assertEqual((exhaustion["total"], exhaustion["total_end"]), (10, 19))
        self.assertFalse(detachment["visible"])
        self.assertFalse(efficacy["visible"])
        self.assertEqual(response.context["rows"][1]["week"], self.previous_week)
        self.assertNotContains(response, "volunteer-")
        participant = User.objects.get(username="volunteer-0")
        browser = Client()
        browser.force_login(participant)
        browser.post(reverse("research_consent"), {"action": "withdraw"})
        self.assertFalse(any(cell["visible"] for row in self.client.get(self.report).context["rows"] for cell in row["cells"]))
        self.assertTrue(participant.weekly_checkins.exists())
        browser.post(reverse("research_consent"), {"action": "join"})
        self.assertFalse(any(cell["visible"] for row in self.client.get(self.report).context["rows"] for cell in row["cells"]))


class PsychologistWorkspaceTests(TestCase):
    def setUp(self):
        self.worker = account("demo-worker")
        self.psychologist = specialist("demo-psychologist")
        self.client.force_login(self.psychologist)
        self.worker_browser = Client()
        self.worker_browser.force_login(self.worker)
        self.connection = CareConnection.objects.create(psychologist=self.psychologist, member=self.worker)
        self.checkin = WeeklyCheckIn.objects.create(
            user=self.worker, week_start=week_monday(), exhaustion=5, detachment=4, efficacy=2,
        )
        JournalEntry.objects.create(user=self.worker, title="Private journal marker", body="Private")
        self.client_url = reverse("psychologist_client", args=[self.connection.pk])
        self.followup = reverse("psychologist_followup", args=[self.connection.pk])
        self.dashboard = reverse("psychologist_home")

    def accept(self):
        self.client.post(reverse("connection_action", args=[self.connection.pk]), {"action": "accept"})
        self.connection.refresh_from_db()

    def test_review_recommendation_and_revocation(self):
        self.assertRedirects(self.client.get(self.client_url), self.dashboard)
        self.accept()
        response = self.client.get(self.client_url)
        self.assertContains(response, 'data-i18n="detachment_level"')
        self.assertNotContains(response, "Private journal marker")
        self.assertEqual(self.client.get(self.dashboard).context["review_count"], 1)
        choice = {"request_version": self.connection.requested_at.isoformat()}
        self.client.post(self.followup, {
            **choice, "action": "review", "review_version": response.context["review_version"],
        })
        self.assertEqual(self.client.get(self.dashboard).context["review_count"], 0)
        self.checkin.mood = 2
        self.checkin.save(update_fields=["mood", "updated_at"])
        self.assertEqual(self.client.get(self.dashboard).context["review_count"], 1)
        self.client.post(self.followup, {**choice, "action": "suggest", "resource": "recovery"})
        directory = reverse("psychologist_directory")
        self.assertContains(self.worker_browser.get(directory), "psych_received_suggestion")
        self.worker_browser.post(reverse("revoke_connection", args=[self.connection.pk]))
        self.assertRedirects(self.client.get(self.client_url), self.dashboard)
        self.assertNotContains(self.worker_browser.get(directory), "psych_received_suggestion")
        self.worker_browser.post(directory, {"psychologist_id": self.psychologist.pk})
        self.accept()
        self.client.post(self.followup, {**choice, "action": "suggest", "resource": "workload"})
        self.connection.refresh_from_db()
        self.assertEqual(self.connection.suggested_resource, "")

    def test_demo_and_another_specialist(self):
        self.accept()
        self.assertRedirects(self.client.get(reverse("psychologist_demo")), self.dashboard)
        self.client.force_login(specialist("other-psychologist"))
        self.assertRedirects(self.client.get(self.client_url), self.dashboard)
        self.assertRedirects(self.client.post(self.followup, {"action": "suggest", "resource": "recovery"}), self.dashboard)

    def test_sun_and_fairy_are_scoped_to_their_home_pages(self):
        self.assertContains(Client().get(reverse("home")), 'id="sun-button"')
        self.assertNotContains(Client().get(reverse("login")), 'id="sun-button"')
        dashboard = self.worker_browser.get(reverse("dashboard"))
        self.assertContains(dashboard, 'id="fairy-widget"')
        self.assertNotContains(dashboard, 'id="sun-button"')
        checkin = self.worker_browser.get(reverse("checkin"))
        self.assertNotContains(checkin, 'id="fairy-widget"')
        self.assertContains(checkin, 'id="sun-button"')
        self.assertContains(self.worker_browser.get(reverse("workload")), 'id="sun-button"')
        self.assertNotContains(self.client.get(self.dashboard), 'id="sun-button"')
        self.assertNotContains(self.client.get(self.dashboard), 'id="fairy-widget"')
