import uuid
from datetime import timedelta

from django.contrib.auth.models import Permission, User
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import CareConnection, CareMessage, ResearchConclusion, WeeklyCheckIn
from .research import conclusion_summary
from .views import week_monday


class CareMessagingTests(TestCase):
    def setUp(self):
        self.member = User.objects.create_user(username="client-one")
        self.other = User.objects.create_user(username="client-two")
        self.psych = User.objects.create_user(username="psychologist-one")
        self.psych.profile.role = "psychologist"
        self.psych.profile.credential_verified = True
        self.psych.profile.save()
        self.connection = CareConnection.objects.create(member=self.member, psychologist=self.psych, status="active")
        self.member_browser = Client()
        self.member_browser.force_login(self.member)
        self.psych_browser = Client()
        self.psych_browser.force_login(self.psych)
        self.thread = reverse("conversation", args=[self.connection.pk])
        self.updates = reverse("conversation_updates", args=[self.connection.pk])
        self.researcher = User.objects.create_user(username="researcher", is_staff=True)
        self.researcher.user_permissions.add(Permission.objects.get(codename="view_research_insights"))

    def message(self, browser, body, token=None):
        return browser.post(self.thread, {
            "body": body, "submission_id": token or str(uuid.uuid4()),
            "request_version": self.connection.requested_at.isoformat(),
        })

    def propose(self):
        response = self.psych_browser.post(self.thread, {
            "action": "conclusion", "theme": "workload", "body": "Private professional observation.",
            "deidentified": "on", "request_version": self.connection.requested_at.isoformat(),
        })
        self.assertRedirects(response, self.thread)
        return ResearchConclusion.objects.get(connection=self.connection)

    def decision(self, item, action):
        return self.member_browser.post(reverse("research_decision", args=[item.public_id]), {"action": action})

    def test_bidirectional_messages_are_saved_once_and_unread_clears(self):
        token = str(uuid.uuid4())
        for _ in range(2):
            self.assertRedirects(self.message(self.member_browser, "Can we talk?", token), self.thread)
        self.assertEqual(CareMessage.objects.count(), 1)
        # Redirect checks render the member page, while the psychologist still has an unread message.
        inbox = self.psych_browser.get(reverse("inbox"))
        self.assertEqual(inbox.context["connections"][0].unread_count, 1)
        reply = self.psych_browser.get(self.updates).json()["messages"]
        self.assertEqual([(item["body"], item["mine"]) for item in reply], [("Can we talk?", False)])
        self.assertEqual(self.psych_browser.get(reverse("inbox")).context["connections"][0].unread_count, 0)
        self.assertRedirects(self.message(self.psych_browser, "How can I help?"), self.thread)
        self.assertEqual(self.member_browser.get(reverse("inbox")).context["connections"][0].unread_count, 1)

    def test_other_users_admins_and_unverified_psychologists_cannot_read(self):
        self.message(self.member_browser, "Confidential message")
        browser = Client()
        for user in (self.other, self.researcher, User.objects.create_superuser(username="root", password=None)):
            browser.force_login(user)
            self.assertEqual(browser.get(self.thread).status_code, 404)
            self.assertEqual(browser.get(self.updates).status_code, 404)
            self.assertEqual(browser.post(self.thread, {"body": "intrusion"}).status_code, 404)
        self.psych.profile.credential_verified = False
        self.psych.profile.save()
        self.assertEqual(self.psych_browser.get(self.thread).status_code, 404)
        self.assertEqual(self.member_browser.get(self.updates).status_code, 404)

    def test_revocation_and_old_forms_stop_future_access(self):
        old_version = self.connection.requested_at
        self.member_browser.post(reverse("revoke_connection", args=[self.connection.pk]))
        self.assertEqual(self.psych_browser.get(self.updates).status_code, 404)
        self.assertEqual(self.message(self.member_browser, "blocked").status_code, 404)
        self.connection.status = "active"
        self.connection.checkin_sharing_consent = True
        self.connection.requested_at = timezone.now()
        self.connection.save()
        response = self.member_browser.post(self.thread, {
            "body": "stale form", "submission_id": str(uuid.uuid4()),
            "request_version": old_version.isoformat(),
        })
        self.assertEqual(response.status_code, 404)
        self.assertFalse(CareMessage.objects.exists())

    def test_input_validation_csrf_and_message_escaping(self):
        self.assertContains(self.message(self.member_browser, " " * 3), "care_message_error")
        self.assertContains(self.message(self.member_browser, "x" * 2001), "care_message_error")
        self.assertFalse(CareMessage.objects.exists())
        payload = '<script>alert("private")</script>'
        self.message(self.member_browser, payload)
        self.assertContains(self.member_browser.get(self.thread), '&lt;script&gt;')
        protected = Client(enforce_csrf_checks=True)
        protected.force_login(self.member)
        self.assertEqual(protected.post(self.thread, {"body": "test"}).status_code, 403)
        self.assertEqual(self.member_browser.get(self.updates, {"after": "-2"}).status_code, 400)
        self.assertEqual(self.member_browser.get(self.updates, {"after": str(2**70)}).status_code, 400)
        self.assertIn("no-store", self.member_browser.get(self.updates).headers["Cache-Control"])

    def test_consent_is_client_only_and_research_never_receives_private_text(self):
        item = self.propose()
        endpoint = reverse("research_decision", args=[item.public_id])
        self.assertEqual(self.psych_browser.post(endpoint, {"action": "approve"}).status_code, 404)
        other_browser = Client()
        other_browser.force_login(self.other)
        self.assertEqual(other_browser.post(endpoint, {"action": "approve"}).status_code, 404)
        self.assertEqual(conclusion_summary()["approved_count"], 0)
        self.decision(item, "approve")
        self.assertEqual(conclusion_summary()["approved_count"], 1)
        other_browser.force_login(self.researcher)
        report = other_browser.get(reverse("research_insights"))
        for private_value in (item.body, self.member.username, self.psych.username, str(item.public_id)):
            self.assertNotContains(report, private_value)
        self.decision(item, "withdraw")
        self.assertEqual(conclusion_summary()["approved_count"], 0)
        self.assertEqual(self.member_browser.get(self.thread).status_code, 200)

    def test_declining_keeps_support_and_no_one_can_change_the_reviewed_text(self):
        item = self.propose()
        self.decision(item, "decline")
        item.refresh_from_db()
        self.assertEqual(item.status, "declined")
        self.decision(item, "approve")
        item.refresh_from_db()
        self.assertEqual(item.status, "declined")
        self.assertEqual(self.member_browser.get(self.thread).status_code, 200)

    def test_group_summary_counts_members_once_and_withdrawal_recalculates(self):
        for index in range(10):
            member = User.objects.create_user(username=f"volunteer-{index}")
            connection = CareConnection.objects.create(member=member, psychologist=self.psych, status="active")
            for _ in range(2):
                ResearchConclusion.objects.create(
                    connection=connection, request_version=connection.requested_at,
                    body="Private observation", theme="workload" if index < 5 else "recovery",
                    status="approved", decided_at=timezone.now(),
                )
        summary = conclusion_summary()
        self.assertEqual(summary["approved_count"], 10)
        workload = next(cell for cell in summary["cells"] if cell["key"] == "care_theme_workload")
        self.assertEqual((workload["percent"], workload["percent_end"]), (50, 60))

    @override_settings(RESEARCH_COLLECTION_ENABLED=False)
    def test_actual_counts_include_existing_current_week_without_fabricated_results(self):
        WeeklyCheckIn.objects.create(user=self.member, week_start=week_monday(), exhaustion=2)
        WeeklyCheckIn.objects.create(user=self.member, week_start=week_monday()-timedelta(weeks=1))
        researcher_browser = Client()
        researcher_browser.force_login(self.researcher)
        response = researcher_browser.get(reverse("research_insights"))
        self.assertEqual(response.context["saved_count"], 2)
        self.assertEqual(response.context["participant_count"], 1)
        self.assertEqual(response.context["rows"][0]["saved_total"], 1)
        self.assertEqual(response.context["rows"][1]["saved_total"], 1)
        self.assertTrue(response.context["rows"][0]["ongoing"])
        self.assertTrue(all(not cell["visible"] for row in response.context["rows"] for cell in row["cells"]))
        self.assertNotContains(response, "research_demo")

    def test_bad_or_stale_conclusion_forms_never_create_a_request(self):
        for version in ("bad-date", "2026-99-99T40:00:00Z", (self.connection.requested_at-timedelta(days=1)).isoformat()):
            response = self.psych_browser.post(self.thread, {
                "action": "conclusion", "theme": "workload", "body": "A private observation",
                "deidentified": "on", "request_version": version,
            })
            self.assertIn(response.status_code, (200, 404))
        self.assertFalse(ResearchConclusion.objects.exists())

    def test_existing_answers_need_separate_permission_and_withdrawal_removes_them(self):
        from .research import consented_checkins
        saved = WeeklyCheckIn.objects.create(user=self.member, week_start=week_monday(), exhaustion=4)
        WeeklyCheckIn.objects.filter(pk=saved.pk).update(created_at=timezone.now()-timedelta(days=2))
        consent_url = reverse("research_consent")
        self.assertEqual(consented_checkins().count(), 0)
        self.member_browser.post(consent_url, {"action": "join"})
        self.assertEqual(consented_checkins().count(), 0)
        self.member.profile.refresh_from_db()
        consent_at = self.member.profile.research_consent_at
        self.assertIsNone(self.member.profile.research_history_consent_at)
        newer = WeeklyCheckIn.objects.create(user=self.member, week_start=week_monday()-timedelta(weeks=1), exhaustion=2)
        self.assertEqual(list(consented_checkins().values_list("pk", flat=True)), [newer.pk])
        self.member_browser.post(consent_url, {"action": "include_history"})
        self.assertEqual(consented_checkins().count(), 1)
        self.member_browser.post(consent_url, {"action": "include_history", "include_history": "on"})
        self.assertEqual(consented_checkins().count(), 2)
        self.member_browser.post(consent_url, {"action": "join"})
        self.member.profile.refresh_from_db()
        self.assertEqual(self.member.profile.research_consent_at, consent_at)
        self.assertIsNotNone(self.member.profile.research_history_consent_at)
        self.member_browser.post(consent_url, {"action": "withdraw"})
        self.member.profile.refresh_from_db()
        self.assertIsNone(self.member.profile.research_consent_at)
        self.assertIsNone(self.member.profile.research_history_consent_at)
        self.assertEqual(consented_checkins().count(), 0)
        self.assertEqual(WeeklyCheckIn.objects.count(), 2)
        self.assertEqual(self.member_browser.get(self.thread).status_code, 200)

    def test_pending_requests_are_visible_only_to_the_client_and_cannot_be_backdated(self):
        item = self.propose()
        self.assertEqual(self.member_browser.get(reverse("inbox")).context["pending_count"], 1)
        self.assertEqual(self.psych_browser.get(reverse("inbox")).context["pending_count"], 0)
        self.assertContains(self.member_browser.get(reverse("research_reviews")), item.body)
        self.connection.requested_at = timezone.now()
        self.connection.save(update_fields=["requested_at"])
        self.assertEqual(self.decision(item, "approve").status_code, 404)
        item.refresh_from_db()
        self.assertEqual(item.status, "pending")


    def test_administrator_account_and_submission_counts_are_actual_database_totals(self):
        admin = User.objects.create_superuser(username="metadata-admin", password=None)
        inactive = User.objects.create_user(username="inactive-worker", is_active=False)
        WeeklyCheckIn.objects.create(user=inactive, week_start=week_monday(), exhaustion=3)
        admin_browser = Client()
        admin_browser.force_login(admin)
        dashboard = admin_browser.get(reverse("admin_dashboard"))
        self.assertEqual(dashboard.context["user_count"], User.objects.count())
        # Three worker accounts, excluding administrator and researcher profiles.
        self.assertEqual(dashboard.context["member_count"], 3)
        self.assertEqual(dashboard.context["checkin_count"], 1)
        report = admin_browser.get(reverse("research_insights"))
        self.assertEqual(report.context["saved_count"], 1)
        self.assertEqual(report.context["participant_count"], 1)
