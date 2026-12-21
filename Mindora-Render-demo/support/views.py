import json
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.signing import Signer
from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, Max, Q
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.dateparse import parse_datetime
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .forms import CommunityPostForm, DeleteAccountForm, JournalEntryForm, SignInForm, SignUpForm, WeeklyCheckInForm, WorkloadEntryForm
from .models import CareConnection, CommunityPost, CommunityReport, JournalEntry, RecoveryActivity, ResearchConclusion, UserProfile, WeeklyCheckIn, WorkloadEntry
from .research import INDICATORS, MIN_ANSWERS, MIN_CELL, aggregate_weeks, conclusion_summary, member_checkins
from .psychology import SUPPORT_RESOURCES
from .priority import priority_request as request_priority_support, shared_checkins, support_suggestions
from .garden import daily_steps, garden_progress
from .practices import PRACTICES, activity_label
from .specialists import SPECIALIST_ROLES, profiles_with_public_details


def week_monday(day=None):
    day = day or timezone.localdate()
    return day - timedelta(days=day.weekday())


def monitoring_signal_for(checkins):
    recent = sorted(checkins, key=lambda item: item.week_start)[-2:]
    def has_self_reported_indicator(item):
        return ((item.stress is not None and item.stress >= 4)
                or (item.exhaustion is not None and item.exhaustion >= 4)
                or (item.detachment is not None and item.detachment >= 4)
                or (item.mood is not None and item.mood <= 2)
                or (item.efficacy is not None and item.efficacy <= 2))
    if not recent or recent[-1].week_start < week_monday() - timedelta(days=7) or not has_self_reported_indicator(recent[-1]):
        return "none"
    if len(recent) == 2 and recent[-1].week_start - recent[-2].week_start == timedelta(days=7) and has_self_reported_indicator(recent[-2]):
        return "repeated"
    return "recent"


def profile_for(user):
    profile, _ = UserProfile.objects.get_or_create(user=user)
    return profile


def member_only(view):
    def wrapped(request, *args, **kwargs):
        if request.user.is_superuser:
            return redirect("admin_dashboard")
        role = profile_for(request.user).role
        if role == "psychologist":
            return redirect("psychologist_home")
        if role in {"psychologist_pending", "psychologist_rejected"}:
            return redirect("psychologist_pending")
        return view(request, *args, **kwargs)
    return login_required(wrapped)


def psychologist_only(view):
    def wrapped(request, *args, **kwargs):
        profile = profile_for(request.user)
        if profile.role != "psychologist":
            messages.error(request, "psychologist_access_denied")
            return redirect("dashboard")
        if not profile.credential_verified:
            return render(request, "psychologist/unverified.html", {"profile": profile}, status=403)
        return view(request, *args, **kwargs)
    return login_required(wrapped)


def staff_only(view):
    def wrapped(request, *args, **kwargs):
        if not request.user.is_superuser:
            messages.error(request, "admin_access_denied")
            return redirect("dashboard")
        return view(request, *args, **kwargs)
    return login_required(wrapped)


def home(request):
    if request.user.is_authenticated:
        if request.user.is_superuser:
            return redirect("admin_dashboard")
        role = profile_for(request.user).role
        return redirect("psychologist_home" if role == "psychologist" else "psychologist_pending" if role in {"psychologist_pending", "psychologist_rejected"} else "dashboard")
    return render(request, "support/home.html")


def privacy(request):
    return render(request, "support/privacy.html")


def public_about(request):
    return render(request, "public/about.html")


def healthcare_work(request):
    return render(request, "public/healthcare_work.html")


def burnout_evidence(request):
    return render(request, "public/burnout_evidence.html")


def how_it_works(request):
    return render(request, "public/how_it_works.html")


def public_resources(request):
    return render(request, "public/resources.html")


def signup(request):
    if request.user.is_authenticated:
        return redirect("admin_dashboard" if request.user.is_superuser else "dashboard")
    form = SignUpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, "msg_signup")
        return redirect("psychologist_pending" if profile_for(user).role == "psychologist_pending" else "dashboard")
    return render(request, "registration/signup.html", {"form": form, "research_enabled": settings.RESEARCH_COLLECTION_ENABLED})


class MindoraLoginView(LoginView):
    template_name = "registration/login.html"
    authentication_form = SignInForm
    redirect_authenticated_user = True

    def get_success_url(self):
        if self.request.user.is_superuser:
            return "/admin-console/"
        role = profile_for(self.request.user).role
        if role == "psychologist":
            return "/psychologist/"
        if role in {"psychologist_pending", "psychologist_rejected"}:
            return "/psychologist/pending/"
        return super().get_success_url()


@require_POST
def signout(request):
    logout(request)
    messages.info(request, "msg_logout")
    return redirect("home")


@login_required
@never_cache
def dashboard(request):
    if request.user.is_superuser:
        return redirect("admin_dashboard")
    role = profile_for(request.user).role
    if role == "psychologist":
        return redirect("psychologist_home")
    if role in {"psychologist_pending", "psychologist_rejected"}:
        return redirect("psychologist_pending")
    today = timezone.localdate()
    monday = week_monday(today)
    checkins = list(request.user.weekly_checkins.all()[:8])
    current_checkin = request.user.weekly_checkins.filter(week_start=monday).first()
    week_activities = request.user.recovery_activities.filter(completed_at__date__gte=monday)
    total_activities = request.user.recovery_activities.count()
    recent_shifts = request.user.workload_entries.filter(shift_date__gte=monday)[:7]
    chart_rows = [{"label": item.week_start.strftime("%d %b"), "mood": item.mood, "stress": item.stress, "exhaustion": item.exhaustion} for item in reversed(checkins)]
    return render(request, "support/dashboard.html", {
        "today": today, "week_start": monday, "checkins": checkins, "current_checkin": current_checkin,
        "week_activity_count": week_activities.count(), "total_activities": total_activities,
        "points": total_activities * RecoveryActivity.POINTS, "garden": garden_progress(request.user, today),
        "recent_shifts": recent_shifts, "chart_rows": chart_rows, "monitoring_signal": monitoring_signal_for(checkins),
        "personal_support": support_suggestions(checkins, monday),
    })


@login_required
def psychologist_pending(request):
    if request.user.is_superuser:
        return redirect("admin_dashboard")
    profile = profile_for(request.user)
    if profile.role == "psychologist":
        return redirect("psychologist_home")
    if profile.role not in {"psychologist_pending", "psychologist_rejected"}:
        return redirect("dashboard")
    return render(request, "psychologist/pending.html", {"profile": profile, "rejected": profile.role == "psychologist_rejected"})


@staff_only
def admin_dashboard(request):
    User = get_user_model()
    profiles = UserProfile.objects.all()
    return render(request, "support/admin_dashboard.html", {
        "user_count": User.objects.count(),
        "member_count": profiles.filter(role="member", user__is_staff=False, user__is_superuser=False).count(),
        "psych_pending_count": profiles.filter(role="psychologist_pending").count(),
        "psych_verified_count": profiles.filter(role="psychologist", credential_verified=True).count(),
        "checkin_count": WeeklyCheckIn.objects.count(),
        "community_queue_count": CommunityPost.objects.filter(status="pending").count(),
    })


@login_required
@never_cache
@require_GET
def research_insights(request, *, demo=False):
    if not request.user.is_staff or not request.user.has_perm("support.view_research_insights"):
        return HttpResponseForbidden()
    if demo:
        return redirect("research_insights")
    monday = week_monday()
    rows = aggregate_weeks(monday)
    records = member_checkins()
    repeat_respondents = records.order_by().values("user_id").annotate(weeks=Count("week_start", distinct=True)).filter(weeks__gte=2).count()
    member_activity = Q(user__profile__role="member", user__is_staff=False, user__is_superuser=False)
    recovery_week = RecoveryActivity.objects.filter(member_activity, completed_at__date__gte=monday).count()
    workloads_week = WorkloadEntry.objects.filter(member_activity, shift_date__range=(monday, timezone.localdate())).count()
    last_saved = records.order_by("-updated_at").values_list("updated_at", flat=True).first()
    return render(request, "support/research_insights.html", {
        "research_enabled": settings.RESEARCH_COLLECTION_ENABLED,
        "indicators": INDICATORS, "rows": rows, "latest": rows[0],
        "min_answers": MIN_ANSWERS, "min_cell": MIN_CELL,
        "saved_count": records.count(), "participant_count": records.values("user_id").distinct().count(),
        "repeat_respondents": repeat_respondents, "recovery_week": recovery_week, "workloads_week": workloads_week,
        "last_saved": last_saved, "generated_at": timezone.now(), "conclusion_summary": conclusion_summary() if settings.RESEARCH_COLLECTION_ENABLED else None,
    })


@staff_only
def admin_users(request):
    users = get_user_model().objects.select_related("profile").order_by("-date_joined")[:100]
    return render(request, "support/admin_users.html", {"users": users})


@staff_only
@never_cache
def admin_psychologists(request):
    specialists = UserProfile.objects.filter(role__in=SPECIALIST_ROLES).select_related("user").order_by("user__date_joined")
    return render(request, "support/admin_psychologists.html", {
        "applicants": specialists.filter(role="psychologist_pending"),
        "reviewed": specialists.exclude(role="psychologist_pending"),
    })


def qualification_review_signature(profile, documents):
    qualifications = [
        profile.pk, profile.user.get_full_name(), profile.credential_reference,
        profile.qualification_summary, [(item.pk, item.title) for item in documents],
    ]
    return Signer(salt="mindora.qualification-review").signature(json.dumps(qualifications))


@staff_only
@never_cache
@require_http_methods(["GET", "POST"])
def admin_review_psychologist(request, user_id):
    if request.method == "GET":
        profile = get_object_or_404(profiles_with_public_details(), user_id=user_id, role__in=SPECIALIST_ROLES)
        documents = list(profile.qualification_documents.all())
        return render(request, "support/admin_psychologist_review.html", {
            "profile": profile,
            "documents": documents,
            "can_verify": bool(profile.credential_reference.strip() or documents),
            "review_signature": qualification_review_signature(profile, documents),
        })

    action = request.POST.get("action")
    try:
        with transaction.atomic():
            profiles = UserProfile.objects.select_for_update().filter(user_id=user_id, role__in=SPECIALIST_ROLES)
            if action in {"assign_priority", "remove_priority"}:
                profile = profiles.filter(role="psychologist", credential_verified=True, user__is_active=True, user__is_staff=False).first()
                if profile and (action == "remove_priority" or profile.priority_requested):
                    if action == "assign_priority":
                        UserProfile.objects.filter(priority_assigned=True).exclude(pk=profile.pk).update(priority_assigned=False)
                    profile.priority_assigned = action == "assign_priority"
                    profile.save(update_fields=["priority_assigned"])
            elif action in {"verify", "reject"}:
                profile = get_object_or_404(profiles)
                documents = list(profile.qualification_documents.defer("contents").order_by("created_at", "pk"))
                if profile.role != "psychologist_pending":
                    messages.error(request, "psychologist_review_invalid")
                elif not constant_time_compare(request.POST.get("review_signature", ""), qualification_review_signature(profile, documents)):
                    messages.warning(request, "admin_review_refresh")
                elif action == "verify" and not (profile.credential_reference.strip() or documents):
                    messages.error(request, "psychologist_review_invalid")
                else:
                    approved = action == "verify"
                    profile.role = "psychologist" if approved else "psychologist_rejected"
                    profile.credential_verified = approved
                    profile.priority_assigned = False
                    profile.save(update_fields=["role", "credential_verified", "priority_assigned"])
                    if approved:
                        messages.success(request, "psychologist_verified")
                    else:
                        messages.info(request, "psychologist_declined")
                return redirect("admin_review_psychologist", user_id=user_id)
    except IntegrityError:
        messages.error(request, "priority_assign_retry")
    return redirect("admin_psychologists")


def active_client_connections(psychologist):
    return CareConnection.objects.filter(
        psychologist=psychologist, status="active",
        member__is_active=True, member__profile__role="member",
    )


@psychologist_only
@never_cache
def psychologist_home(request):
    pending = list(CareConnection.objects.filter(
        psychologist=request.user, status="pending",
        member__is_active=True, member__profile__role="member",
    ).select_related("member").order_by("-priority_request", "-requested_at"))
    active = list(active_client_connections(request.user).select_related("member"))
    for item in active:
        totals = shared_checkins(item).aggregate(latest_edit=Max("updated_at"), latest_week=Max("week_start"))
        item.latest_edit = totals["latest_edit"]
        item.latest_week = totals["latest_week"]
        item.needs_review = bool(item.latest_edit and (
            not item.reviewed_through or item.latest_edit > item.reviewed_through
        ))
    active.sort(key=lambda item: (not item.priority_request, not item.needs_review, item.member.username.casefold()))
    return render(request, "psychologist/dashboard.html", {
        "priority_new_count": sum(item.priority_request for item in pending),
        "pending_connections": pending,
        "active_connections": active,
        "review_count": sum(item.needs_review for item in active),
    })


@member_only
def psychologist_directory(request):
    if request.method == "POST":
        psychologist_id = request.POST.get("psychologist_id", "")
        if not psychologist_id.isascii() or not psychologist_id.isdecimal() or len(psychologist_id) > 18:
            return redirect("psychologist_directory")
        consent = request.POST.get("share_checkins") == "on"
        profile = UserProfile.objects.filter(user_id=psychologist_id, role="psychologist", credential_verified=True, user__is_active=True, user__is_staff=False).select_related("user").first()
        if profile and profile.user_id != request.user.id:
            connection, created = CareConnection.objects.get_or_create(
                member=request.user, psychologist=profile.user,
                defaults={"status": "pending", "checkin_sharing_consent": consent},
            )
            if created or CareConnection.objects.filter(pk=connection.pk, status__in=["revoked", "declined"]).update(
                status="pending", checkin_sharing_consent=consent, priority_request=False, shared_at=None, shared_week_start=None, requested_at=timezone.now(),
                updated_at=timezone.now(), reviewed_through=None, suggested_resource="",
            ):
                messages.success(request, "psychologist_request_sent")
        return redirect("psychologist_directory")
    psychologists = profiles_with_public_details().filter(
        role="psychologist", credential_verified=True, user__is_active=True, user__is_staff=False,
    )
    existing = {c.psychologist_id: c for c in CareConnection.objects.filter(member=request.user)}
    for profile in psychologists:
        profile.connection = existing.get(profile.user_id)
        if profile.connection and profile.connection.status == "active":
            profile.suggested_resource = SUPPORT_RESOURCES.get(profile.connection.suggested_resource)
    return render(request, "support/psychologists.html", {"psychologists": psychologists})


@psychologist_only
@require_POST
def connection_action(request, connection_id):
    action = request.POST.get("action")
    if action in {"accept", "decline"}:
        if CareConnection.objects.filter(
            pk=connection_id, psychologist=request.user, status="pending",
            member__is_active=True, member__profile__role="member",
        ).update(status="active" if action == "accept" else "declined", updated_at=timezone.now()):
            messages.success(request, "connection_updated")
    return redirect("psychologist_home")


@psychologist_only
@never_cache
@require_GET
def psychologist_client(request, connection_id):
    connection = active_client_connections(request.user).filter(pk=connection_id).select_related("member").first()
    if not connection:
        return redirect("psychologist_home")
    records = list(shared_checkins(connection).order_by("-week_start")[:20])
    latest_edit = max((item.updated_at for item in records), default=None)
    return render(request, "psychologist/client.html", {
        "connection": connection, "checkins": records, "latest_checkin": records[0] if records else None,
        "review_version": latest_edit.isoformat() if latest_edit and (
            not connection.reviewed_through or latest_edit > connection.reviewed_through
        ) else None,
        "support_resources": SUPPORT_RESOURCES.items(),
    })


@psychologist_only
@never_cache
@require_GET
def psychologist_demo(request):
    return redirect("psychologist_home")


@psychologist_only
@require_POST
def psychologist_followup(request, connection_id):
    connections = active_client_connections(request.user).filter(pk=connection_id)
    connection = connections.first()
    if not connection:
        return redirect("psychologist_home")
    # Ignore actions from an earlier request that was revoked and later reopened.
    try:
        request_version = parse_datetime(request.POST.get("request_version", ""))
    except ValueError:
        request_version = None
    if request_version != connection.requested_at:
        return redirect("psychologist_client", connection_id=connection_id)
    connections = connections.filter(requested_at=request_version)

    action = request.POST.get("action")
    if action == "review":
        try:
            reviewed_through = parse_datetime(request.POST.get("review_version", ""))
        except ValueError:
            reviewed_through = None
        if reviewed_through and timezone.is_aware(reviewed_through) and shared_checkins(connection).filter(
            updated_at=reviewed_through,
        ).exists():
            if connections.filter(
                Q(reviewed_through__isnull=True) | Q(reviewed_through__lt=reviewed_through),
            ).update(reviewed_through=reviewed_through):
                messages.success(request, "psych_review_saved")
    elif action == "suggest":
        resource = request.POST.get("resource", "")
        if (not resource or resource in SUPPORT_RESOURCES) and connections.update(suggested_resource=resource):
            messages.success(request, "psych_suggestion_saved")
    return redirect("psychologist_client", connection_id=connection_id)


@member_only
@require_POST
def revoke_connection(request, connection_id):
    if CareConnection.objects.filter(
        pk=connection_id, member=request.user, status__in=["pending", "active"],
    ).update(
        status="revoked", checkin_sharing_consent=False, shared_at=None, shared_week_start=None, updated_at=timezone.now(),
        reviewed_through=None, suggested_resource="",
    ):
        messages.success(request, "sharing_revoked")
    return redirect("psychologist_directory")


@member_only
@never_cache
@require_http_methods(["GET", "POST"])
def priority_request(request):
    return request_priority_support(request)


@member_only
@require_POST
def stop_sharing_checkins(request, connection_id):
    if CareConnection.objects.filter(pk=connection_id, member=request.user, status="active").update(
        checkin_sharing_consent=False, shared_at=None, shared_week_start=None, reviewed_through=None,
    ):
        messages.success(request, "stop_sharing_saved")
    return redirect("conversation", connection_id=connection_id)


@member_only
@never_cache
def weekly_checkin(request):
    monday = week_monday()
    current = request.user.weekly_checkins.filter(week_start=monday).first()
    if request.method == "POST":
        form = WeeklyCheckInForm(request.POST, instance=current)
        if form.is_valid():
            item = form.save(commit=False)
            item.user = request.user
            item.week_start = monday
            item.save()
            messages.success(request, "msg_checkin")
            return redirect("checkin")
    else:
        form = WeeklyCheckInForm(instance=current)
    return render(request, "support/checkin.html", {
        "form": form, "checkin": current, "week_start": monday,
        "personal_support": support_suggestions(list(request.user.weekly_checkins.all()[:2]), monday),
        "research_enabled": settings.RESEARCH_COLLECTION_ENABLED and not request.user.is_staff,
    })


@member_only
@never_cache
def recovery(request):
    if request.method == "POST":
        key = request.POST.get("activity", "")
        if key in PRACTICES:
            RecoveryActivity.objects.create(user=request.user, activity=key, minutes=PRACTICES[key]["minutes"])
            messages.success(request, "msg_activity")
        return redirect("recovery")
    selected = request.GET.get("practice", "breathing")
    selected = {"grounding": "senses", "reflection": "kindness", "transition": "body_scan"}.get(selected, selected)
    if selected not in PRACTICES:
        selected = "breathing"
    logs = [(activity_label(item.activity), item.completed_at) for item in request.user.recovery_activities.all()[:8]]
    return render(request, "support/recovery.html", {
        "activities": PRACTICES.items(), "selected": selected, "practice": PRACTICES[selected], "logs": logs,
    })


@member_only
@never_cache
@require_GET
def garden(request):
    today = timezone.localdate()
    return render(request, "support/garden.html", {
        "garden": garden_progress(request.user, today), "today": today,
    })


@member_only
@require_POST
def complete_garden_step(request):
    today = timezone.localdate()
    activity = request.POST.get("activity")
    if request.POST.get("day") != today.isoformat():
        messages.info(request, "garden_choices_refreshed")
    elif activity in {step.activity for step in daily_steps(today)}:
        _, created = request.user.recovery_activities.get_or_create(
            activity=activity, garden_day=today, defaults={"minutes": 1},
        )
        messages.success(request, "garden_step_saved" if created else "garden_step_already")
    return redirect("garden")


@member_only
def report(request):
    monday = week_monday()
    week_start = monday - timedelta(days=7 * 7)
    checkins = list(request.user.weekly_checkins.filter(week_start__gte=week_start).order_by("week_start"))
    week_logs = request.user.recovery_activities.filter(completed_at__date__gte=monday)
    shifts = request.user.workload_entries.filter(shift_date__gte=monday)
    avg_mood = request.user.weekly_checkins.filter(week_start=monday).aggregate(value=Avg("mood"))["value"]
    average_load = shifts.aggregate(value=Avg("perceived_load"))["value"]
    paired_weeks = 0
    for checkin in checkins:
        end = checkin.week_start + timedelta(days=6)
        has_self_report = any(getattr(checkin, field) is not None for field in ("mood", "stress", "exhaustion", "detachment", "efficacy"))
        if has_self_report and request.user.workload_entries.filter(shift_date__range=(checkin.week_start, end)).exists():
            paired_weeks += 1
    monitoring_signal = monitoring_signal_for(checkins)
    return render(request, "support/report.html", {
        "checkins": checkins, "week_activity_count": week_logs.count(), "week_shift_count": shifts.count(),
        "week_checkin_count": request.user.weekly_checkins.filter(week_start=monday).count(),
        "week_hours": sum(x.duration_hours for x in shifts), "avg_mood": round(avg_mood, 1) if avg_mood is not None else None,
        "average_load": round(average_load, 1) if average_load is not None else None,
        "paired_weeks": paired_weeks, "monitoring_signal": monitoring_signal,
    })


@member_only
def workload(request):
    if request.method == "POST":
        form = WorkloadEntryForm(request.POST, language=request.LANGUAGE_CODE)
        if form.is_valid():
            record = form.save(commit=False)
            record.user = request.user
            record.save()
            messages.success(request, "msg_shift")
            return redirect("workload")
    else:
        form = WorkloadEntryForm(initial={"shift_date": timezone.localdate(), "duration_hours": 8, "consecutive_shifts": 1}, language=request.LANGUAGE_CODE)
    entries = request.user.workload_entries.all()[:20]
    average_load = request.user.workload_entries.aggregate(value=Avg("perceived_load"))["value"]
    return render(request, "support/workload.html", {"form": form, "entries": entries, "average_load": round(average_load, 1) if average_load else None})


@member_only
def resources(request):
    return render(request, "support/resources.html")


@member_only
def community(request):
    form = CommunityPostForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        post = form.save(commit=False)
        post.user = request.user
        post.alias = request.user.username
        post.save()
        messages.success(request, "msg_post")
        return redirect("community")
    posts = CommunityPost.objects.filter(status="approved").select_related("user")[:50]
    own_posts = request.user.community_posts.all()[:10]
    return render(request, "support/community.html", {"form": form, "posts": posts, "own_posts": own_posts})


@member_only
@require_POST
def report_post(request, post_id):
    post = CommunityPost.objects.filter(pk=post_id, status="approved").first()
    if post and post.user_id != request.user.id:
        CommunityReport.objects.get_or_create(post=post, reporter=request.user, defaults={"reason": "Reported by a member"})
        messages.info(request, "msg_report")
    return redirect("community")


@member_only
def settings_page(request):
    delete_form = DeleteAccountForm()
    if request.method == "POST" and request.POST.get("action") == "delete":
        delete_form = DeleteAccountForm(request.POST)
    if request.method == "POST" and request.POST.get("action") == "delete" and delete_form.is_valid():
        user = request.user
        logout(request)
        user.delete()
        messages.success(request, "msg_delete")
        return redirect("home")
    return render(request, "support/settings.html", {
        "delete_form": delete_form, "profile": profile_for(request.user),
        "research_enabled": settings.RESEARCH_COLLECTION_ENABLED and not request.user.is_staff,
        "conclusions": ResearchConclusion.objects.filter(connection__member=request.user).select_related("connection__psychologist")[:100],
    })


@member_only
@require_POST
def update_research_consent(request):
    profile = profile_for(request.user)
    action = request.POST.get("action")
    if action == "withdraw":
        UserProfile.objects.filter(pk=profile.pk).update(research_consent_at=None, research_history_consent_at=None)
        messages.success(request, "research_withdrawn")
    elif action == "join" and settings.RESEARCH_COLLECTION_ENABLED and not request.user.is_staff:
        # An idempotent opt-in keeps the original start date on repeat submissions.
        UserProfile.objects.filter(pk=profile.pk, research_consent_at__isnull=True).update(
            research_consent_at=timezone.now(),
            research_history_consent_at=timezone.now() if request.POST.get("include_history") == "on" else None,
        )
        messages.success(request, "research_joined")
    elif action == "include_history" and settings.RESEARCH_COLLECTION_ENABLED and not request.user.is_staff and request.POST.get("include_history") == "on":
        UserProfile.objects.filter(pk=profile.pk, research_consent_at__isnull=False, research_history_consent_at__isnull=True).update(research_history_consent_at=timezone.now())
        messages.success(request, "research_history_allowed")
    return redirect("settings")


@member_only
def journal(request):
    if request.method == "POST":
        form = JournalEntryForm(request.POST)
        if form.is_valid():
            entry = form.save(commit=False)
            entry.user = request.user
            entry.save()
            messages.success(request, "journal_saved")
            return redirect("journal")
    else:
        form = JournalEntryForm()
    entries = request.user.journal_entries.all()[:50]
    return render(request, "support/journal.html", {"form": form, "entries": entries, "editing": False})


@member_only
def journal_edit(request, entry_id):
    entry = JournalEntry.objects.filter(pk=entry_id, user=request.user).first()
    if not entry:
        return redirect("journal")
    if request.method == "POST":
        form = JournalEntryForm(request.POST, instance=entry)
        if form.is_valid():
            form.save()
            messages.success(request, "journal_saved")
            return redirect("journal")
    else:
        form = JournalEntryForm(instance=entry)
    return render(request, "support/journal.html", {"form": form, "entries": request.user.journal_entries.all()[:50], "editing": True, "editing_entry": entry})


@member_only
@require_POST
def journal_delete(request, entry_id):
    JournalEntry.objects.filter(pk=entry_id, user=request.user).delete()
    messages.success(request, "journal_deleted")
    return redirect("journal")


@member_only
def export_data(request):
    user = request.user
    data = {
        "account": {"pseudonym": user.username, "created": user.date_joined.isoformat()},
        "privacy_accepted_at": profile_for(user).privacy_accepted_at,
        "privacy_version": profile_for(user).privacy_version,
        "research_consent_at": profile_for(user).research_consent_at,
        "research_history_consent_at": profile_for(user).research_history_consent_at,
        "weekly_checkins": list(user.weekly_checkins.values("week_start", "mood", "stress", "exhaustion", "detachment", "efficacy", "created_at")),
        "recovery_activities": list(user.recovery_activities.values("activity", "minutes", "completed_at")),
        "messages_sent": list(user.caremessage_set.values("connection_id", "body", "created_at")),
        "research_permissions": list(user.care_connections.filter(research_conclusions__isnull=False).values("research_conclusions__public_id", "research_conclusions__body", "research_conclusions__theme", "research_conclusions__status", "research_conclusions__created_at", "research_conclusions__decided_at")),
        "workload_entries": list(user.workload_entries.values("shift_date", "shift_type", "duration_hours", "perceived_load", "consecutive_shifts")),
        "community_posts": list(user.community_posts.values("alias", "body", "status", "created_at")),
        "journal_entries": list(user.journal_entries.values("title", "body", "created_at", "updated_at")),
    }
    payload = json.dumps(data, ensure_ascii=False, indent=2, default=str)
    response = HttpResponse(payload, content_type="application/json; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="mindora-my-data.json"'
    return response
