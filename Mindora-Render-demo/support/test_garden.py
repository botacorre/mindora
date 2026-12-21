import json
import re
from datetime import datetime, timedelta, timezone as utc

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .garden import daily_steps, garden_progress
from .models import RecoveryActivity, UserProfile, WeeklyCheckIn
from .practices import PRACTICES


class GardenAndRecoveryTests(TestCase):
    def setUp(self):
        self.worker = get_user_model().objects.create_user(username="worker")
        self.client.force_login(self.worker)
        self.today = timezone.localdate()
        self.garden_url = reverse("garden")
        self.recovery_url = reverse("recovery")

    def test_existing_historical_actions_count_once_per_local_day(self):
        instant = datetime(2026, 1, 8, 20, 30, tzinfo=utc.utc)
        checkin = WeeklyCheckIn.objects.create(user=self.worker, week_start=instant.date(), stress=5)
        WeeklyCheckIn.objects.filter(pk=checkin.pk).update(created_at=instant)
        for hours_before in (0, 1, 2):
            entry = self.worker.recovery_activities.create(activity="breathing")
            self.worker.recovery_activities.filter(pk=entry.pk).update(completed_at=instant - timedelta(hours=hours_before))
        local_day = timezone.localdate(instant)
        checkin.refresh_from_db()
        checkin.stress = 1
        checkin.save()
        garden = garden_progress(self.worker, local_day)
        self.assertEqual(garden["care_count"], 2)
        self.assertEqual(garden["stage"], 1)
        self.assertTrue(garden["watered_today"])

    def test_dashboard_and_garden_share_progress_with_five_milestones(self):
        for day in range(8):
            entry = self.worker.recovery_activities.create(activity="grounding")
            self.worker.recovery_activities.filter(pk=entry.pk).update(
                completed_at=timezone.now() - timedelta(days=day * 2),
            )
        for page in (reverse("dashboard"), self.garden_url):
            response = self.client.get(page)
            self.assertContains(response, "stage-4")
            self.assertContains(response, "care-blossom")
            garden = response.context["garden"]
            self.assertEqual(garden["care_count"], 8)
            self.assertEqual(len(garden["milestones"]), 5)
            self.assertTrue(garden["watered_today"])

    def test_daily_choices_rotate_and_post_is_idempotent(self):
        steps = daily_steps(self.today)
        self.assertEqual(len(set(steps)), 3)
        self.assertNotEqual(steps, daily_steps(self.today + timedelta(days=1)))
        activity = steps[0].activity
        endpoint = reverse("complete_garden_step")
        self.client.post(endpoint, {"activity": activity, "day": (self.today - timedelta(days=1)).isoformat()})
        self.client.post(endpoint, {"activity": "grounding", "day": self.today.isoformat()})
        self.assertFalse(self.worker.recovery_activities.exists())
        for step in (steps[0], steps[0], steps[1]):
            response = self.client.post(endpoint, {"activity": step.activity, "day": self.today.isoformat()})
            self.assertRedirects(response, self.garden_url)
        self.assertEqual(self.worker.recovery_activities.count(), 2)
        response = self.client.get(self.garden_url)
        self.assertEqual(response.context["garden"]["care_count"], 1)
        self.assertEqual([item["done"] for item in response.context["garden"]["daily_steps"]], [True, True, False])

    def test_check_in_saved_through_the_normal_form_counts_as_a_day(self):
        response = self.client.post(reverse("checkin"), {"mood": "3", "exhaustion": "2"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(garden_progress(self.worker, self.today)["care_count"], 1)
        self.assertTrue(garden_progress(self.worker, self.today)["watered_today"])

    def test_garden_access_and_isolation(self):
        self.worker.recovery_activities.create(activity="grounding")
        outsider = get_user_model().objects.create_user(username="outsider")
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(self.garden_url).context["garden"]["care_count"], 0)
        UserProfile.objects.filter(user=outsider).update(role="psychologist")
        self.assertRedirects(self.client.get(self.garden_url), reverse("psychologist_home"), fetch_redirect_response=False)
        self.client.logout()
        self.assertEqual(self.client.get(self.garden_url).status_code, 302)
        self.assertEqual(Client(enforce_csrf_checks=True).post(reverse("complete_garden_step")).status_code, 403)

    def test_each_selected_practice_has_three_steps_and_can_be_saved(self):
        for key, practice in PRACTICES.items():
            response = self.client.get(self.recovery_url, {"practice": key})
            self.assertContains(response, f'data-practice="{key}"')
            self.assertContains(response, "data-practice-item", count=3)
            self.assertNotContains(response, "transition_body")
            self.assertRedirects(self.client.post(self.recovery_url, {"activity": key}), self.recovery_url)
            self.assertTrue(self.worker.recovery_activities.filter(activity=key, minutes=practice["minutes"]).exists())
        self.assertContains(self.client.get(self.recovery_url, {"practice": "unknown"}), 'data-practice="breathing"')
        self.client.post(self.recovery_url, {"activity": "garden_water"})
        self.assertEqual(self.worker.recovery_activities.count(), len(PRACTICES))
        self.assertEqual(garden_progress(self.worker, self.today)["care_count"], 1)

    def test_new_interface_has_copy_in_every_language(self):
        catalog = json.loads((settings.BASE_DIR / "static/mindora/translations.json").read_text())
        pages = [self.client.get(self.garden_url)]
        for key in PRACTICES:
            pages.append(self.client.get(self.recovery_url, {"practice": key}))
        for response in pages:
            keys = set(re.findall(r'data-i18n="(garden_[a-z_]+|practice_[a-z0-9_]+)"', response.content.decode()))
            for language in ("ru", "en", "kk"):
                for key in keys:
                    self.assertTrue(catalog[language][key])

    def test_privacy_policy_and_settings_share_all_sections(self):
        policy = self.client.get(reverse("privacy")).content.decode()
        settings_page = self.client.get(reverse("settings")).content.decode()
        for key in (
            "privacy_accounts_body", "privacy_records_body", "privacy_journal_body",
            "privacy_control_body", "psych_sharing_privacy_body", "privacy_community_body",
            "research_privacy_summary", "care_privacy", "care_consent_explanation",
            "privacy_priority_body", "privacy_professional_body", "privacy_signup_body",
            "privacy_local_limit", "not_diagnostic",
        ):
            self.assertIn('data-i18n="' + key + '"', policy)
            self.assertIn('data-i18n="' + key + '"', settings_page)

    def test_new_interactive_practices_and_previous_links(self):
        for previous, current in {
            "grounding": "senses", "reflection": "kindness", "transition": "body_scan",
        }.items():
            response = self.client.get(self.recovery_url, {"practice": previous})
            self.assertContains(response, 'data-practice="' + current + '"')
            self.assertContains(response, "data-practice-star aria-label=", count=3)
        for activity in ("senses", "kindness", "body_scan", "muscle_relaxation"):
            response = self.client.get(self.recovery_url, {"practice": activity})
            self.assertContains(response, "data-practice-star aria-label=", count=3)
            self.assertRedirects(self.client.post(self.recovery_url, {"activity": activity}), self.recovery_url)

    def test_workload_explanation_and_valid_shift_save(self):
        page = self.client.get(reverse("workload"))
        self.assertContains(page, 'data-i18n="workload_why_record"')
        self.assertContains(page, "https://www.who.int/tools/occupational-hazards-in-health-sector/psycho-social-risks-mental-health")
        self.assertContains(page, "https://pubmed.ncbi.nlm.nih.gov/36008065/")
        response = self.client.post(reverse("workload"), {
            "shift_date": self.today.isoformat(), "shift_type": "day",
            "duration_hours": 8, "perceived_load": 4, "consecutive_shifts": 1,
        })
        self.assertRedirects(response, reverse("workload"))
        self.assertEqual(self.worker.workload_entries.count(), 1)
