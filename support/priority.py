from datetime import timedelta

from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect, render
from django.contrib import messages
from django.utils import timezone

from .models import CareConnection, UserProfile


# The scores are project prompts for reflection and do not estimate crisis risk.
RULES = (
    ("stress", "Стресс", True, "grounding", "Высокая оценка стресса", "Заметьте, что вокруг"),
    ("exhaustion", "Истощение", True, "transition", "Высокая оценка истощения", "Переключитесь после смены"),
    ("detachment", "Отстранённость от работы", True, "reflection", "Вы отметили отстранённость от работы", "Подведите итог смены"),
    ("efficacy", "Ощущение эффективности", False, "reflection", "Низкая оценка ощущения эффективности", "Подведите итог смены"),
    ("mood", "Настроение", False, "breathing", "Низкая оценка настроения", "Мягкая дыхательная пауза"),
)


def priority_specialist():
    return UserProfile.objects.filter(
        priority_assigned=True, role="psychologist", credential_verified=True,
        user__is_active=True, user__is_staff=False,
    ).select_related("user").first()


def support_suggestions(checkins, monday):
    recent = [record for record in checkins if monday - timedelta(days=7) <= record.week_start <= monday][:2]
    rows = []
    suggestions = []
    seen = set()
    strong = 0
    repeated = False
    if not recent:
        return {"rows": rows, "suggestions": suggestions, "letter": False}
    for field, label, high, practice, reason, title in RULES:
        value = getattr(recent[0], field)
        if value is None or not (value >= 4 if high else value <= 2):
            continue
        previous = getattr(recent[1], field) if len(recent) == 2 else None
        consecutive = len(recent) == 2 and recent[0].week_start - recent[1].week_start == timedelta(days=7)
        repeat = consecutive and previous is not None and (previous >= 4 if high else previous <= 2)
        repeated = repeated or repeat
        strong += value == (5 if high else 1)
        rows.append({"field": field, "label": label, "value": value, "previous": previous, "date": recent[0].week_start})
        if practice not in seen:
            suggestions.append({"practice": practice, "reason": reason, "title": title, "field": field})
            seen.add(practice)
    return {"rows": rows, "suggestions": suggestions[:3], "letter": strong > 0 or repeated or len(rows) >= 3}


def shared_checkins(connection, records=None):
    records = records if records is not None else connection.member.weekly_checkins.all()
    if not connection.checkin_sharing_consent:
        return records.none()
    if connection.priority_request:
        return records.filter(week_start=connection.shared_week_start, updated_at__lte=connection.shared_at) if connection.shared_at else records.none()
    return records


def priority_request(request):
    # Caller restricts this route to a member account.
    if request.user.is_staff:
        raise Http404
    if request.method == "POST":
        if request.POST.get("approve_request") != "on":
            return redirect("priority_request")
        with transaction.atomic():
            specialist = priority_specialist()
            if specialist is None or str(specialist.user_id) != request.POST.get("specialist"):
                return redirect("priority_request")
            share = request.POST.get("share_latest") == "on"
            latest = request.user.weekly_checkins.select_for_update().first() if share else None
            if share and (latest is None or latest.updated_at.isoformat() != request.POST.get("checkin_version")):
                messages.warning(request, "priority_changed_checkin")
                return redirect("priority_request")
            now = timezone.now()
            connection, created = CareConnection.objects.select_for_update().get_or_create(
                member=request.user, psychologist=specialist.user,
                defaults={"priority_request": True, "checkin_sharing_consent": bool(latest),
                          "shared_week_start": latest.week_start if latest else None, "shared_at": now if latest else None},
            )
            if not created and (not connection.priority_request or connection.status in {"revoked", "declined"}):
                if connection.status in {"revoked", "declined"}:
                    connection.status = "pending"
                    connection.requested_at = now
                    connection.suggested_resource = ""
                connection.priority_request = True
                connection.checkin_sharing_consent = bool(latest)
                connection.shared_week_start = latest.week_start if latest else None
                connection.shared_at = now if latest else None
                connection.reviewed_through = None
                connection.save()
            return redirect("priority_request")

    specialist = priority_specialist()
    connection = request.user.care_connections.filter(psychologist=specialist.user).first() if specialist else None
    latest = request.user.weekly_checkins.first()
    return render(request, "support/priority_request.html", {"specialist": specialist, "connection": connection,
                  "latest": latest, "checkin_version": latest.updated_at.isoformat() if latest else ""})
