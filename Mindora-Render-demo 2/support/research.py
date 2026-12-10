from datetime import timedelta

from django.db.models import Count, F, Q

from .models import WeeklyCheckIn


INDICATORS = (
    ("exhaustion", "research_exhaustion", "Истощение · 4–5", Q(exhaustion__gte=4)),
    ("detachment", "research_detachment", "Отстранённость · 4–5", Q(detachment__gte=4)),
    ("efficacy", "research_efficacy", "Сниженная эффективность · 1–2", Q(efficacy__lte=2)),
)
MIN_ANSWERS = 10
MIN_CELL = 5
WEEK_COUNT = 8


def aggregate_weeks(current_monday, *, demo):
    weeks = [current_monday - timedelta(weeks=offset) for offset in range(1, WEEK_COUNT + 1)]
    if demo:
        # Fictional totals and trends. No demo accounts or records are saved.
        counts = {
            week: {
                "exhaustion_valid": 40, "exhaustion_flag": 16 + (7 - index) // 2,
                "detachment_valid": 38, "detachment_flag": 10 + (7 - index) // 2,
                "efficacy_valid": 36, "efficacy_flag": 7 + (7 - index) // 2,
            }
            for index, week in enumerate(weeks)
        }
    else:
        columns = {}
        for field, _, _, cutoff in INDICATORS:
            valid = Q(**{f"{field}__range": (1, 5)})
            columns[f"{field}_valid"] = Count("user_id", filter=valid, distinct=True)
            columns[f"{field}_flag"] = Count("user_id", filter=valid & cutoff, distinct=True)
        grouped = (
            WeeklyCheckIn.objects.filter(
                week_start__in=weeks,
                user__is_staff=False,
                user__is_superuser=False,
                user__is_active=True,
                user__profile__role="member",
                user__profile__research_consent_at__isnull=False,
                created_at__gte=F("user__profile__research_consent_at"),
            )
            .order_by()
            .values("week_start")
            .annotate(**columns)
        )
        counts = {row["week_start"]: row for row in grouped}

    rows = []
    for week in weeks:
        totals = counts.get(week, {})
        cells = []
        for field, key, label, _ in INDICATORS:
            total = totals.get(f"{field}_valid", 0)
            flagged = totals.get(f"{field}_flag", 0)
            cell = {"key": key, "label": label}
            if total < MIN_ANSWERS or min(flagged, total - flagged) < MIN_CELL:
                cell["visible"] = False
            elif demo:
                cell.update(visible=True, percent=(flagged * 100 + total // 2) // total, total=total)
            else:
                percent_floor = flagged * 10 // total * 10
                total_floor = total // 10 * 10
                cell.update(
                    visible=True, percent=percent_floor, percent_end=percent_floor + 10,
                    total=total_floor, total_end=total_floor + 9,
                )
            cells.append(cell)
        rows.append({"week": week, "cells": cells})
    return rows
