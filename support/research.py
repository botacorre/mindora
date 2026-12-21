from datetime import timedelta

from django.conf import settings
from django.db.models import Count, F, OuterRef, Q, Subquery

from .models import ResearchConclusion, WeeklyCheckIn


INDICATORS = (
    ("exhaustion", "research_exhaustion", "Истощение · 4–5", Q(exhaustion__gte=4)),
    ("detachment", "research_detachment", "Отстранённость · 4–5", Q(detachment__gte=4)),
    ("efficacy", "research_efficacy", "Низкая самооценка эффективности · 1–2", Q(efficacy__lte=2)),
)
MIN_ANSWERS = 10
MIN_CELL = 5
WEEK_COUNT = 8


def member_checkins():
    return WeeklyCheckIn.objects.filter(
        user__is_staff=False, user__is_superuser=False,
        user__profile__role="member",
    )


def consented_checkins():
    return member_checkins().filter(user__is_active=True, user__profile__research_consent_at__isnull=False).filter(
        Q(user__profile__research_history_consent_at__isnull=False)
        | Q(created_at__gte=F("user__profile__research_consent_at")),
    )


def summary_cell(total, flagged):
    if not total:
        return {"visible": False, "reason_key": "research_no_eligible"}
    if total < MIN_ANSWERS or min(flagged, total - flagged) < MIN_CELL:
        return {"visible": False, "reason_key": "research_small_group"}
    percent_floor = flagged * 10 // total * 10
    total_floor = total // 10 * 10
    return {
        "visible": True, "percent": percent_floor, "percent_end": percent_floor + 10,
        "total": total_floor, "total_end": total_floor + 9,
    }


def aggregate_weeks(current_monday):
    weeks = [current_monday - timedelta(weeks=offset) for offset in range(WEEK_COUNT)]
    columns = {}
    for field, _, _, cutoff in INDICATORS:
        valid = Q(**{f"{field}__range": (1, 5)})
        columns[f"{field}_valid"] = Count("user_id", filter=valid, distinct=True)
        columns[f"{field}_flag"] = Count("user_id", filter=valid & cutoff, distinct=True)
    counts = {}
    if settings.RESEARCH_COLLECTION_ENABLED:
        grouped = consented_checkins().filter(week_start__in=weeks).order_by().values("week_start").annotate(**columns)
        counts = {row["week_start"]: row for row in grouped}
    saved = {
        row["week_start"]: row["total"] for row in
        member_checkins().filter(week_start__in=weeks).order_by().values("week_start").annotate(total=Count("pk"))
    }
    rows = []
    for week in weeks:
        totals = counts.get(week, {})
        cells = [
            {"key": key, "label": label, **summary_cell(totals.get(f"{field}_valid", 0), totals.get(f"{field}_flag", 0))}
            for field, key, label, _ in INDICATORS
        ]
        rows.append({"week": week, "cells": cells, "saved_total": saved.get(week, 0), "ongoing": week == current_monday})
    return rows


def conclusion_summary():
    # Each member contributes at most one currently approved observation.
    approved = ResearchConclusion.objects.filter(
        status="approved", connection__member__is_active=True,
        request_version=F("connection__requested_at"),
        connection__member__profile__role="member", connection__member__is_staff=False,
        connection__psychologist__is_active=True, connection__psychologist__profile__credential_verified=True,
        connection__psychologist__profile__role="psychologist",
    )
    latest = approved.filter(connection__member_id=OuterRef("connection__member_id")).order_by("-decided_at", "-id")
    observations = approved.filter(pk=Subquery(latest.values("pk")[:1]))
    totals = {row["theme"]: row["total"] for row in observations.order_by().values("theme").annotate(total=Count("pk"))}
    total = sum(totals.values())
    return {
        "approved_count": total,
        "cells": [
            {"key": f"care_theme_{theme}", "label": label, **summary_cell(total, totals.get(theme, 0))}
            for theme, label in ResearchConclusion.THEME_CHOICES
        ],
    }
