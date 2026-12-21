from urllib.parse import urlsplit
import re

from django import forms
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .messaging import allowed_connections
from .models import CareAppointment


class AppointmentForm(forms.ModelForm):
    class Meta:
        model = CareAppointment
        fields = ("mode", "starts_at", "video_url", "location")
        labels = {"mode": "Формат", "starts_at": "Дата и время (Алматы)", "video_url": "Ссылка Google Meet", "location": "Адрес и место встречи"}
        widgets = {"starts_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")}

    def clean(self):
        data = super().clean()
        when = data.get("starts_at")
        if when and when <= timezone.now():
            self.add_error("starts_at", "Выберите время в будущем.")
        if data.get("mode") == "video":
            parsed = urlsplit(data.get("video_url") or "")
            if parsed.scheme != "https" or parsed.netloc != "meet.google.com" or not re.fullmatch(r"/[a-z]{3}-[a-z]{4}-[a-z]{3}", parsed.path):
                self.add_error("video_url", "Вставьте ссылку вида https://meet.google.com/abc-defg-hij.")
            else:
                data["video_url"] = f"https://meet.google.com{parsed.path}"
            data["location"] = ""
        elif data.get("mode") == "in_person":
            if not data.get("location"):
                self.add_error("location", "Укажите место встречи.")
            data["video_url"] = ""
        return data


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def appointments(request, connection_id):
    connection = get_object_or_404(allowed_connections(request.user), pk=connection_id)
    member = request.user.pk == connection.member_id
    form = AppointmentForm()
    if request.method == "POST":
        with transaction.atomic():
            connection = get_object_or_404(allowed_connections(request.user).select_for_update(of=("self",)), pk=connection_id)
            if request.POST.get("request_version") != connection.requested_at.isoformat():
                raise Http404
            action = request.POST.get("action")
            if action == "propose" and not member:
                form = AppointmentForm(request.POST)
                if form.is_valid():
                    item = form.save(commit=False)
                    if not connection.appointments.filter(request_version=connection.requested_at, starts_at=item.starts_at, status__in=("proposed", "accepted")).exists():
                        item.connection = connection
                        item.request_version = connection.requested_at
                        item.save()
                    return redirect("appointments", connection_id=connection.pk)
            elif action in {"accept", "decline", "cancel"}:
                if not member and action != "cancel":
                    raise Http404
                item = get_object_or_404(connection.appointments, pk=get_valid_id(request.POST.get("appointment")), request_version=connection.requested_at)
                if item.starts_at > timezone.now():
                    if item.status == "proposed" and action in {"accept", "decline"}:
                        item.status = "accepted" if action == "accept" else "declined"
                        item.save(update_fields=["status"])
                    elif action == "cancel" and item.status in {"accepted", "proposed"}:
                        item.status = "cancelled"
                        item.save(update_fields=["status"])
                return redirect("appointments", connection_id=connection.pk)
            else:
                raise Http404
    items = connection.appointments.filter(request_version=connection.requested_at, starts_at__gte=timezone.now()).exclude(status__in=("cancelled", "declined"))
    return render(request, "support/appointments.html", {"connection": connection, "member": member, "form": form,
                  "appointments": items, "request_version": connection.requested_at.isoformat()})


def get_valid_id(value):
    if not value or not value.isascii() or not value.isdecimal() or len(value) > 18:
        raise Http404
    return int(value)
