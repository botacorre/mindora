import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class UserProfile(models.Model):
    ROLE_CHOICES = [("member", "Healthcare worker"), ("psychologist_pending", "Psychologist (pending verification)"), ("psychologist", "Psychologist"), ("psychologist_rejected", "Psychologist application declined")]
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    role = models.CharField(max_length=24, choices=ROLE_CHOICES, default="member")
    credential_reference = models.CharField(max_length=120, blank=True, help_text="Verified by a site administrator before access is granted")
    credential_verified = models.BooleanField(default=False)
    specialties = models.CharField(max_length=240, blank=True)
    public_bio = models.TextField(blank=True)
    contact_instructions = models.CharField(max_length=300, blank=True, help_text="Optional safe instructions for arranging an appointment")
    research_consent_at = models.DateTimeField(null=True, blank=True, editable=False)
    research_history_consent_at = models.DateTimeField(null=True, blank=True, editable=False)

    def clean(self):
        if self.credential_verified and (self.role != "psychologist" or not self.credential_reference.strip()):
            raise ValidationError("A psychologist role and credential reference are required before verification.")

    def __str__(self):
        return f"{self.user.username} ({self.get_role_display()})"


class CareConnection(models.Model):
    STATUS_CHOICES = [("pending", "Pending"), ("active", "Active"), ("declined", "Declined"), ("revoked", "Revoked")]
    member = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="care_connections")
    psychologist = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="client_connections")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="pending")
    checkin_sharing_consent = models.BooleanField(default=True)
    requested_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    reviewed_through = models.DateTimeField(null=True, blank=True)
    suggested_resource = models.CharField(max_length=24, blank=True)
    member_read_message_id = models.PositiveBigIntegerField(default=0, editable=False)
    psychologist_read_message_id = models.PositiveBigIntegerField(default=0, editable=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["member", "psychologist"], name="one_care_connection_per_pair")]
        ordering = ["-updated_at"]

    def __str__(self):
        return f"{self.member.username} → {self.psychologist.username} ({self.status})"


class CareMessage(models.Model):
    connection = models.ForeignKey(CareConnection, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    body = models.TextField(max_length=2000)
    submission_id = models.UUIDField(default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["connection", "sender", "submission_id"], name="unique_care_message_submission")]


class ResearchConclusion(models.Model):
    THEME_CHOICES = [("exhaustion", "Exhaustion"), ("detachment", "Detachment from work"), ("efficacy", "Perceived effectiveness"), ("workload", "Workload"), ("recovery", "Recovery and support")]
    STATUS_CHOICES = [("pending", "Pending client approval"), ("approved", "Approved by client"), ("declined", "Declined"), ("withdrawn", "Withdrawn")]
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    connection = models.ForeignKey(CareConnection, on_delete=models.CASCADE, related_name="research_conclusions")
    body = models.TextField(max_length=2000)
    theme = models.CharField(max_length=20, choices=THEME_CHOICES)
    request_version = models.DateTimeField(editable=False)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="pending")
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class WeeklyCheckIn(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="weekly_checkins")
    week_start = models.DateField(help_text="Monday of the ISO calendar week")
    mood = models.PositiveSmallIntegerField(null=True, blank=True)
    stress = models.PositiveSmallIntegerField(null=True, blank=True)
    exhaustion = models.PositiveSmallIntegerField(null=True, blank=True)
    detachment = models.PositiveSmallIntegerField(null=True, blank=True)
    efficacy = models.PositiveSmallIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-week_start"]
        constraints = [models.UniqueConstraint(fields=["user", "week_start"], name="one_checkin_per_user_week")]
        permissions = [("view_research_insights", "Can view aggregate research insights")]

    def __str__(self):
        return f"{self.user.username}: {self.week_start}"


class JournalEntry(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="journal_entries")
    title = models.CharField(max_length=120, blank=True)
    body = models.TextField(max_length=4000)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return self.title or f"Private note · {self.created_at:%Y-%m-%d}"


class RecoveryActivity(models.Model):
    ACTIVITY_CHOICES = [
        ("breathing", "Two-minute breathing pause"),
        ("grounding", "Three-minute grounding"),
        ("reflection", "Five-minute reflection"),
        ("transition", "After-shift transition"),
        ("garden_water", "Water break"),
        ("garden_shoulders", "Release your shoulders"),
        ("garden_light", "Look towards daylight"),
        ("garden_pause", "Quiet pause"),
        ("garden_kindness", "A kind thought"),
        ("garden_senses", "Notice your surroundings"),
    ]
    POINTS = 10
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="recovery_activities")
    activity = models.CharField(max_length=20, choices=ACTIVITY_CHOICES)
    minutes = models.PositiveSmallIntegerField(default=2)
    completed_at = models.DateTimeField(auto_now_add=True)
    garden_day = models.DateField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-completed_at"]
        constraints = [models.UniqueConstraint(
            fields=["user", "activity", "garden_day"], name="one_garden_step_per_activity_day",
        )]


class WorkloadEntry(models.Model):
    SHIFT_CHOICES = [("day", "Day shift"), ("night", "Night shift"), ("mixed", "Mixed/other")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="workload_entries")
    shift_date = models.DateField()
    shift_type = models.CharField(max_length=8, choices=SHIFT_CHOICES)
    duration_hours = models.PositiveSmallIntegerField()
    perceived_load = models.PositiveSmallIntegerField()
    consecutive_shifts = models.PositiveSmallIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-shift_date", "-created_at"]


class CommunityPost(models.Model):
    STATUS_CHOICES = [("pending", "Pending review"), ("approved", "Approved"), ("hidden", "Hidden")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="community_posts")
    alias = models.CharField(max_length=32)
    body = models.CharField(max_length=700)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="pending")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class CommunityReport(models.Model):
    post = models.ForeignKey(CommunityPost, on_delete=models.CASCADE, related_name="reports")
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="community_reports")
    reason = models.CharField(max_length=180, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["post", "reporter"], name="one_report_per_post_user")]
