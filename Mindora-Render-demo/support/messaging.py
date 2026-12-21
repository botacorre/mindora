import uuid

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, F, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from .models import CareConnection, CareMessage, ResearchConclusion


class MessageForm(forms.Form):
    body = forms.CharField(max_length=2000, widget=forms.Textarea(attrs={"rows": 3, "maxlength": 2000}))
    submission_id = forms.UUIDField(widget=forms.HiddenInput)
    request_version = forms.DateTimeField(widget=forms.HiddenInput)


class ConclusionForm(forms.ModelForm):
    deidentified = forms.BooleanField(required=True)
    request_version = forms.DateTimeField(widget=forms.HiddenInput)

    class Meta:
        model = ResearchConclusion
        fields = ("theme", "body")
        widgets = {"body": forms.Textarea(attrs={"rows": 5, "maxlength": 2000})}


def allowed_connections(user):
    if user.is_staff or user.is_superuser:
        return CareConnection.objects.none()
    return CareConnection.objects.filter(
        Q(member=user) | Q(psychologist=user),
        status="active",
        member__is_active=True, member__is_staff=False, member__profile__role="member",
        psychologist__is_active=True, psychologist__is_staff=False, psychologist__profile__role="psychologist",
        psychologist__profile__credential_verified=True,
    )


def mark_read(connection, user, last_id):
    field = "member_read_message_id" if user.pk == connection.member_id else "psychologist_read_message_id"
    CareConnection.objects.filter(pk=connection.pk, **{f"{field}__lt": last_id}).update(**{field: last_id})


@login_required
@never_cache
@require_GET
def inbox(request):
    connections = allowed_connections(request.user).select_related("member", "psychologist")
    is_member = getattr(request.user, "profile", None) and request.user.profile.role == "member"
    read_field = "member_read_message_id" if is_member else "psychologist_read_message_id"
    connections = connections.annotate(unread_count=Count(
        "messages", filter=Q(messages__id__gt=F(read_field)) & ~Q(messages__sender=request.user), distinct=True,
    ))
    pending_count = ResearchConclusion.objects.filter(connection__member=request.user, status="pending").count() if is_member else 0
    return render(request, "support/inbox.html", {"connections": connections, "is_member": is_member, "pending_count": pending_count})


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def conversation(request, connection_id):
    connection = get_object_or_404(allowed_connections(request.user).select_related("member", "psychologist"), pk=connection_id)
    is_member = request.user.pk == connection.member_id
    message_form = MessageForm(initial={"submission_id": uuid.uuid4(), "request_version": connection.requested_at.isoformat()})
    conclusion_form = ConclusionForm()
    if request.method == "POST":
        if request.POST.get("action") == "conclusion" and not is_member:
            if not settings.RESEARCH_COLLECTION_ENABLED:
                raise Http404
            conclusion_form = ConclusionForm(request.POST)
            if conclusion_form.is_valid():
                with transaction.atomic():
                    current = get_object_or_404(allowed_connections(request.user).select_for_update(), pk=connection.pk)
                    if conclusion_form.cleaned_data["request_version"] != current.requested_at:
                        raise Http404
                    item = conclusion_form.save(commit=False)
                    item.connection = current
                    item.request_version = current.requested_at
                    item.save()
                messages.success(request, "care_conclusion_requested")
                return redirect("conversation", connection_id=connection.pk)
        else:
            message_form = MessageForm(request.POST)
            if message_form.is_valid():
                with transaction.atomic():
                    current = get_object_or_404(allowed_connections(request.user).select_for_update(), pk=connection.pk)
                    if message_form.cleaned_data["request_version"] != current.requested_at:
                        raise Http404
                    CareMessage.objects.get_or_create(
                        connection=current, sender=request.user,
                        submission_id=message_form.cleaned_data["submission_id"],
                        defaults={"body": message_form.cleaned_data["body"]},
                    )
                return redirect("conversation", connection_id=connection.pk)
    try:
        before = int(request.GET.get("before", "0"))
        if before < 0 or before > 2**63 - 1:
            raise ValueError
    except ValueError:
        raise Http404
    history = connection.messages.all()
    if before:
        history = history.filter(id__lt=before)
    records = list(reversed(list(history.order_by("-id")[:100])))
    for item in records:
        item.mine = item.sender_id == request.user.pk
    if records:
        mark_read(connection, request.user, records[-1].pk)
    return render(request, "support/conversation.html", {
        "connection": connection, "is_member": is_member,
        "partner": connection.psychologist if is_member else connection.member,
        "records": records, "last_id": records[-1].pk if records else 0,
        "earlier_id": records[0].pk if records and connection.messages.filter(id__lt=records[0].pk).exists() else None,
        "message_form": message_form, "conclusion_form": conclusion_form,
        "upcoming_appointments": connection.appointments.filter(
            request_version=connection.requested_at, starts_at__gte=timezone.now(), status__in=["proposed", "accepted"],
        ).count(),
        "conclusions": connection.research_conclusions.all()[:20],
        "research_enabled": settings.RESEARCH_COLLECTION_ENABLED,
        "pending_count": ResearchConclusion.objects.filter(connection__member=request.user, status="pending").count() if is_member else 0,
    })


@login_required
@never_cache
@require_GET
def conversation_updates(request, connection_id):
    connection = get_object_or_404(allowed_connections(request.user), pk=connection_id)
    try:
        after = int(request.GET.get("after", "0"))
        if after < 0 or after > 2**63 - 1:
            raise ValueError
    except ValueError:
        return JsonResponse({"error": "invalid_cursor"}, status=400)
    records = list(connection.messages.filter(id__gt=after).order_by("id")[:100])
    if records:
        mark_read(connection, request.user, records[-1].pk)
    return JsonResponse({"messages": [{
        "id": item.pk, "body": item.body, "mine": item.sender_id == request.user.pk,
        "created_at": timezone.localtime(item.created_at).isoformat(),
    } for item in records]})


@login_required
@never_cache
@require_GET
def research_reviews(request):
    if request.user.is_staff or request.user.profile.role != "member":
        raise Http404
    return render(request, "support/research_reviews.html", {
        "conclusions": ResearchConclusion.objects.filter(connection__member=request.user).select_related("connection__psychologist")[:100],
    })


@login_required
@require_POST
def research_decision(request, public_id):
    if request.user.is_staff or request.user.profile.role != "member":
        raise Http404
    with transaction.atomic():
        item = get_object_or_404(
            ResearchConclusion.objects.select_for_update().select_related("connection"),
            public_id=public_id, connection__member=request.user,
        )
        action = request.POST.get("action")
        if action in {"approve", "decline"} and item.status == "pending":
            if action == "approve" and not settings.RESEARCH_COLLECTION_ENABLED:
                raise Http404
            if action == "approve" and not allowed_connections(request.user).filter(pk=item.connection_id, requested_at=item.request_version).exists():
                raise Http404
            item.status = "approved" if action == "approve" else "declined"
        elif action == "withdraw" and item.status == "approved":
            item.status = "withdrawn"
        else:
            return redirect("settings")
        item.decided_at = timezone.now()
        item.save(update_fields=["status", "decided_at"])
    messages.success(request, "care_consent_saved")
    return redirect("settings")


@login_required
@never_cache
@require_GET
def psychologist_notifications(request):
    if request.user.is_staff or request.user.profile.role != "psychologist" or not request.user.profile.credential_verified:
        raise Http404
    connections = allowed_connections(request.user).filter(psychologist=request.user).annotate(
        unread_count=Count("messages", filter=Q(messages__id__gt=F("psychologist_read_message_id")) & ~Q(messages__sender=request.user), distinct=True),
    )
    unread = sum(item.unread_count for item in connections)
    pending = CareConnection.objects.filter(
        psychologist=request.user, status="pending", member__is_active=True,
        member__profile__role="member",
    ).count()
    return JsonResponse({"unread": unread, "pending": pending})
