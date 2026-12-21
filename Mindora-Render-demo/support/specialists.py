from io import BytesIO

from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Prefetch, Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods
from PIL import Image, ImageOps

from .forms import phone_validator
from .models import ProfessionalPhoto, QualificationDocument, UserProfile


MAX_DOCUMENTS = 5
MAX_UPLOAD = 4 * 1024 * 1024
SPECIALIST_ROLES = ("psychologist", "psychologist_pending", "psychologist_rejected")


def profiles_with_public_details():
    return UserProfile.objects.select_related("user", "professional_photo").defer(
        "professional_photo__jpeg",
    ).prefetch_related(Prefetch(
        "qualification_documents",
        queryset=QualificationDocument.objects.defer("contents").order_by("created_at", "pk"),
    ))


@login_required
@never_cache
@require_GET
def professional_preview(request):
    if request.user.is_staff or request.user.is_superuser:
        raise Http404
    profile = get_object_or_404(profiles_with_public_details(), user=request.user, role__in=SPECIALIST_ROLES)
    return render(request, "psychologist/profile_preview.html", {"profile": profile})


def image_jpeg(upload):
    if upload.size > MAX_UPLOAD:
        raise forms.ValidationError("Максимальный размер файла — 4 МБ.")
    try:
        with Image.open(upload) as source:
            if source.format not in {"JPEG", "PNG"} or source.width * source.height > 16_000_000:
                raise ValueError
            picture = ImageOps.exif_transpose(source).convert("RGB")
            picture.thumbnail((1000, 1000))
            buffer = BytesIO()
            picture.save(buffer, format="JPEG", quality=86, optimize=True)
            return buffer.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError):
        raise forms.ValidationError("Загрузите корректное фото JPG или PNG до 16 мегапикселей.") from None


class ProfessionalForm(forms.ModelForm):
    full_name = forms.CharField(label="Полное имя", max_length=150)
    email = forms.EmailField(label="Профессиональная почта")
    phone = forms.CharField(widget=forms.TextInput(attrs={"type": "tel"}), label="Рабочий телефон", max_length=30, validators=[phone_validator])
    photo = forms.FileField(label="Фото JPG или PNG, до 4 МБ", required=False, widget=forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png"}))
    remove_photo = forms.BooleanField(label="Удалить фото", required=False)

    class Meta:
        model = UserProfile
        fields = ("full_name", "email", "phone", "publish_email", "publish_phone", "experience_years",
                  "specialties", "qualification_summary", "credential_reference", "public_bio",
                  "contact_instructions", "priority_requested", "photo", "remove_photo")
        labels = {
            "publish_email": "Показывать рабочую почту в каталоге", "publish_phone": "Показывать рабочий телефон в каталоге",
            "experience_years": "Стаж в годах", "specialties": "Направления работы",
            "qualification_summary": "Образование и сертификаты для каталога",
            "credential_reference": "Номер документа или ссылка для администратора",
            "public_bio": "О себе и опыте", "contact_instructions": "Город и условия очного приёма",
            "priority_requested": "Подать заявку на роль психолога приоритетной поддержки",
        }
        widgets = {"public_bio": forms.Textarea(attrs={"rows": 4})}

    def clean_full_name(self):
        name = " ".join(self.cleaned_data["full_name"].split())
        if len(name.split()) < 2:
            raise forms.ValidationError("Укажите имя и фамилию.")
        return name

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if get_user_model().objects.filter(email__iexact=email).exclude(pk=self.instance.user_id).exists():
            raise forms.ValidationError("Этот адрес уже используется.")
        return email

    def clean_public_bio(self):
        bio = self.cleaned_data["public_bio"]
        if len(bio) > 2000:
            raise forms.ValidationError("Описание должно быть не длиннее 2000 символов.")
        return bio

    def clean_photo(self):
        upload = self.cleaned_data["photo"]
        return image_jpeg(upload) if upload else None

    def clean_experience_years(self):
        years = self.cleaned_data["experience_years"]
        if years is not None and years > 80:
            raise forms.ValidationError("Укажите стаж от 0 до 80 лет.")
        return years


class QualificationForm(forms.Form):
    title = forms.CharField(max_length=90, label="Название сертификата")
    document = forms.FileField(label="Сертификат PDF, JPG или PNG, до 4 МБ",
                               widget=forms.ClearableFileInput(attrs={"accept": "application/pdf,image/jpeg,image/png"}))

    def clean_document(self):
        upload = self.cleaned_data["document"]
        if upload.size > MAX_UPLOAD:
            raise forms.ValidationError("Максимальный размер файла — 4 МБ.")
        if upload.read(5) == b"%PDF-":
            upload.seek(0)
            contents = upload.read()
            if b"%%EOF" not in contents[-2048:]:
                raise forms.ValidationError("Загрузите корректный PDF.")
            return "pdf", contents
        upload.seek(0)
        return "jpg", image_jpeg(upload)


def reset_verification(profile):
    profile.credential_verified = False
    profile.priority_assigned = False
    profile.role = "psychologist_pending"
    profile.save(update_fields=["credential_verified", "priority_assigned", "role"])


@login_required
@never_cache
@require_http_methods(["GET", "POST"])
def professional_profile(request):
    profile = get_object_or_404(UserProfile, user=request.user, role__in=SPECIALIST_ROLES)
    if request.user.is_staff or request.user.is_superuser:
        raise Http404
    form = ProfessionalForm(instance=profile, initial={
        "full_name": request.user.get_full_name(), "email": request.user.email,
    })
    document_form = QualificationForm()
    if request.method == "POST":
        action = request.POST.get("action")
        with transaction.atomic():
            profile = UserProfile.objects.select_for_update().get(pk=profile.pk)
            if action == "upload":
                document_form = QualificationForm(request.POST, request.FILES)
                if document_form.is_valid():
                    if profile.qualification_documents.count() >= MAX_DOCUMENTS:
                        document_form.add_error("document", "Можно загрузить до пяти сертификатов.")
                    else:
                        kind, data = document_form.cleaned_data["document"]
                        QualificationDocument.objects.create(
                            profile=profile, title=document_form.cleaned_data["title"], file_type=kind, contents=data,
                        )
                        reset_verification(profile)
                        return redirect("professional_profile")
            elif action == "remove":
                document_id = request.POST.get("document_id", "")
                if not document_id.isascii() or not document_id.isdecimal() or len(document_id) > 18:
                    raise Http404
                item = get_object_or_404(profile.qualification_documents, pk=document_id)
                item.delete()
                reset_verification(profile)
                return redirect("professional_profile")
            elif action == "save":
                form = ProfessionalForm(request.POST, request.FILES, instance=profile, initial={
                    "full_name": request.user.get_full_name(), "email": request.user.email,
                })
                if form.is_valid():
                    profile = form.save()
                    user = request.user
                    first_name, last_name = form.cleaned_data["full_name"].split(" ", 1)
                    user.first_name, user.last_name = first_name, last_name
                    user.email = form.cleaned_data["email"]
                    user.save(update_fields=["first_name", "last_name", "email"])
                    photo = form.cleaned_data["photo"]
                    if photo:
                        ProfessionalPhoto.objects.update_or_create(profile=profile, defaults={"jpeg": photo})
                    elif form.cleaned_data["remove_photo"]:
                        ProfessionalPhoto.objects.filter(profile=profile).delete()
                    if set(form.changed_data) & {"full_name", "credential_reference", "qualification_summary"}:
                        reset_verification(profile)
                    elif not profile.priority_requested and profile.priority_assigned:
                        UserProfile.objects.filter(pk=profile.pk).update(priority_assigned=False)
                    messages.success(request, "professional_profile_saved")
                    return redirect("professional_profile")
    return render(request, "psychologist/profile.html", {"form": form, "document_form": document_form,
                  "certificates": profile.qualification_documents.defer("contents"), "profile": profile})


@login_required
@never_cache
@require_GET
def professional_photo(request, profile_id):
    photos = ProfessionalPhoto.objects.filter(profile_id=profile_id, profile__user__is_active=True)
    if not request.user.is_superuser:
        photos = photos.filter(Q(profile__user=request.user) |
                               Q(profile__role="psychologist", profile__credential_verified=True))
    return HttpResponse(bytes(get_object_or_404(photos).jpeg), content_type="image/jpeg")


@login_required
@never_cache
@require_GET
def qualification_download(request, document_id):
    files = QualificationDocument.objects.all()
    if not request.user.is_superuser:
        files = files.filter(profile__user=request.user)
    document = get_object_or_404(files, pk=document_id)
    content_type = "application/pdf" if document.file_type == "pdf" else "image/jpeg"
    response = FileResponse(BytesIO(document.contents), as_attachment=True,
                            filename=f"qualification-{document.pk}.{document.file_type}", content_type=content_type)
    response["Content-Security-Policy"] = "sandbox"
    return response
