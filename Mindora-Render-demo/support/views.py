import json
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.db.models import Avg
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import CommunityPostForm, DeleteAccountForm, JournalEntryForm, SignInForm, SignUpForm, WeeklyCheckInForm, WorkloadEntryForm
from .models import CareConnection, CommunityPost, CommunityReport, JournalEntry, RecoveryActivity, UserProfile, WeeklyCheckIn, WorkloadEntry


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
    return render(request, "registration/signup.html", {"form": form})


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
    tree_stage = min(5, total_activities)
    recent_shifts = request.user.workload_entries.filter(shift_date__gte=monday)[:7]
    chart_rows = [{"label": item.week_start.strftime("%d %b"), "mood": item.mood, "stress": item.stress, "exhaustion": item.exhaustion} for item in reversed(checkins)]
    return render(request, "support/dashboard.html", {
        "today": today, "week_start": monday, "checkins": checkins, "current_checkin": current_checkin,
        "week_activity_count": week_activities.count(), "total_activities": total_activities,
        "points": total_activities * RecoveryActivity.POINTS, "tree_stage": tree_stage,
        "recent_shifts": recent_shifts, "chart_rows": chart_rows, "monitoring_signal": monitoring_signal_for(checkins),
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
        "member_count": profiles.filter(role="member").count(),
        "psych_pending_count": profiles.filter(role="psychologist_pending").count(),
        "psych_verified_count": profiles.filter(role="psychologist", credential_verified=True).count(),
        "checkin_count": WeeklyCheckIn.objects.count(),
        "community_queue_count": CommunityPost.objects.filter(status="pending").count(),
    })


@staff_only
def admin_users(request):
    users = get_user_model().objects.select_related("profile").order_by("-date_joined")[:100]
    return render(request, "support/admin_users.html", {"users": users})


@staff_only
def admin_psychologists(request):
    applicants = UserProfile.objects.filter(role="psychologist_pending").select_related("user").order_by("user__date_joined")
    return render(request, "support/admin_psychologists.html", {"applicants": applicants})


@staff_only
@require_POST
def admin_review_psychologist(request, user_id):
    profile = UserProfile.objects.filter(user_id=user_id, role="psychologist_pending").first()
    action = request.POST.get("action")
    if profile and action == "verify" and profile.credential_reference.strip():
        profile.role = "psychologist"
        profile.credential_verified = True
        profile.save(update_fields=["role", "credential_verified"])
        messages.success(request, "psychologist_verified")
    elif profile and action == "reject":
        profile.role = "psychologist_rejected"
        profile.credential_verified = False
        profile.save(update_fields=["role", "credential_verified"])
        messages.info(request, "psychologist_declined")
    else:
        messages.error(request, "psychologist_review_invalid")
    return redirect("admin_psychologists")


@psychologist_only
def psychologist_home(request):
    connections = CareConnection.objects.filter(psychologist=request.user, status__in=["pending", "active"]).select_related("member")
    return render(request, "psychologist/dashboard.html", {
        "profile": profile_for(request.user),
        "pending_connections": connections.filter(status="pending"),
        "active_connections": connections.filter(status="active"),
    })


@member_only
def psychologist_directory(request):
    if request.method == "POST":
        psychologist_id = request.POST.get("psychologist_id")
        profile = UserProfile.objects.filter(user_id=psychologist_id, role="psychologist", credential_verified=True).select_related("user").first()
        if profile and profile.user_id != request.user.id:
            CareConnection.objects.update_or_create(
                member=request.user, psychologist=profile.user,
                defaults={"status": "pending", "checkin_sharing_consent": True},
            )
            messages.success(request, "psychologist_request_sent")
        return redirect("psychologist_directory")
    psychologists = UserProfile.objects.filter(role="psychologist", credential_verified=True).select_related("user")
    existing = {c.psychologist_id: c for c in CareConnection.objects.filter(member=request.user)}
    for profile in psychologists:
        profile.connection = existing.get(profile.user_id)
    return render(request, "support/psychologists.html", {"psychologists": psychologists})


@psychologist_only
@require_POST
def connection_action(request, connection_id):
    connection = CareConnection.objects.filter(pk=connection_id, psychologist=request.user, status="pending").first()
    if connection:
        action = request.POST.get("action")
        if action in {"accept", "decline"}:
            connection.status = "active" if action == "accept" else "declined"
            connection.save(update_fields=["status", "updated_at"])
            messages.success(request, "connection_updated")
    return redirect("psychologist_home")


@psychologist_only
def psychologist_client(request, connection_id):
    connection = CareConnection.objects.filter(pk=connection_id, psychologist=request.user, status="active", checkin_sharing_consent=True).select_related("member").first()
    if not connection:
        return redirect("psychologist_home")
    records = connection.member.weekly_checkins.all()[:20]
    return render(request, "psychologist/client.html", {"connection": connection, "checkins": records})


@member_only
@require_POST
def revoke_connection(request, connection_id):
    connection = CareConnection.objects.filter(pk=connection_id, member=request.user, status__in=["pending", "active"]).first()
    if connection:
        connection.status = "revoked"
        connection.checkin_sharing_consent = False
        connection.save(update_fields=["status", "checkin_sharing_consent", "updated_at"])
        messages.success(request, "sharing_revoked")
    return redirect("psychologist_directory")


@member_only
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
    return render(request, "support/checkin.html", {"form": form, "checkin": current, "week_start": monday})


@member_only
def recovery(request):
    activity_catalog = [
        {"key": "breathing", "minutes": 2, "icon": "◌", "title_key": "breathing_2", "body_key": "breath_body"},
        {"key": "grounding", "minutes": 3, "icon": "✳", "title_key": "mindful", "body_key": "grounding_body"},
        {"key": "reflection", "minutes": 5, "icon": "♡", "title_key": "relax_5", "body_key": "reflection_body"},
        {"key": "transition", "minutes": 2, "icon": "↗", "title_key": "transition", "body_key": "transition_body"},
    ]
    if request.method == "POST":
        key = request.POST.get("activity", "")
        selected = next((x for x in activity_catalog if x["key"] == key), None)
        if selected:
            RecoveryActivity.objects.create(user=request.user, activity=selected["key"], minutes=selected["minutes"])
            messages.success(request, "msg_activity")
        return redirect("recovery")
    activity_labels = {"breathing": "breathing_2", "grounding": "mindful", "reflection": "relax_5", "transition": "transition"}
    logs = [{"activity_key": activity_labels[item.activity], "completed_at": item.completed_at} for item in request.user.recovery_activities.all()[:8]]
    return render(request, "support/recovery.html", {"activities": activity_catalog, "logs": logs})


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
    return render(request, "support/settings.html", {"delete_form": delete_form, "profile": profile_for(request.user)})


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
        "weekly_checkins": list(user.weekly_checkins.values("week_start", "mood", "stress", "exhaustion", "detachment", "efficacy", "created_at")),
        "recovery_activities": list(user.recovery_activities.values("activity", "minutes", "completed_at")),
        "workload_entries": list(user.workload_entries.values("shift_date", "shift_type", "duration_hours", "perceived_load", "consecutive_shifts")),
        "community_posts": list(user.community_posts.values("alias", "body", "status", "created_at")),
        "journal_entries": list(user.journal_entries.values("title", "body", "created_at", "updated_at")),
    }
    payload = json.dumps(data, ensure_ascii=False, indent=2, default=str)
    response = HttpResponse(payload, content_type="application/json; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="mindora-my-data.json"'
    return response
