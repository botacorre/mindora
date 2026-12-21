from django import forms
from django.db import transaction
from django.utils import timezone
from django.core.validators import RegexValidator
from django.contrib.auth.forms import UserCreationForm, AuthenticationForm
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.models import User
from django.utils.text import slugify
from .consent import PRIVACY_VERSION
from .models import JournalEntry, WeeklyCheckIn, WorkloadEntry, CommunityPost, UserProfile


phone_validator = RegexValidator(r"^\+?[0-9][0-9 ()-]{5,27}[0-9]$", "Укажите номер телефона с кодом страны.")


class SignUpForm(UserCreationForm):
    account_type = forms.ChoiceField(choices=[("member", "Healthcare worker"), ("psychologist", "Psychologist"), ("priority", "Priority support psychologist")])
    username = forms.RegexField(regex=r"^[A-Za-z0-9_.-]{3,30}$", max_length=30, required=False)
    full_name = forms.CharField(max_length=150, required=False, widget=forms.TextInput(attrs={"autocomplete": "name"}))
    email = forms.EmailField(required=False, max_length=254, widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    phone = forms.CharField(max_length=30, required=False, validators=[phone_validator], widget=forms.TextInput(attrs={"type": "tel"}))
    research_opt_in = forms.BooleanField(required=False)
    privacy_accepted = forms.BooleanField(error_messages={"required": "Подтвердите, что вы прочитали правила конфиденциальности."})

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email", "first_name", "last_name")

    def clean_email(self):
        email = self.cleaned_data.get("email", "").strip().lower()
        if email and get_user_model().objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists. Sign in instead.")
        return email

    def clean(self):
        cleaned = super().clean()
        account_type = cleaned.get("account_type")
        if account_type == "member":
            if not cleaned.get("username"):
                self.add_error("username", "Choose a pseudonym for your account.")
        elif account_type in {"psychologist", "priority"}:
            full_name = " ".join(cleaned.get("full_name", "").split())
            if len(full_name.split()) < 2:
                self.add_error("full_name", "Enter your full name.")
            if not cleaned.get("email"):
                self.add_error("email", "A professional email is required for credential review.")
            if not cleaned.get("phone"):
                self.add_error("phone", "Укажите номер телефона.")
            cleaned["full_name"] = full_name
        return cleaned

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=False)
        account_type = self.cleaned_data["account_type"]
        if account_type in {"psychologist", "priority"}:
            full_name = self.cleaned_data["full_name"]
            parts = full_name.split()
            user.first_name = parts[0]
            user.last_name = " ".join(parts[1:])
            slug = slugify(full_name)[:60] or "psychologist"
            base = f"{slug}-{user.pk or 'applicant'}"
            candidate = base
            suffix = 2
            while get_user_model().objects.filter(username=candidate).exists():
                candidate = f"{base}-{suffix}"
                suffix += 1
            user.username = candidate
        user.email = self.cleaned_data.get("email", "")
        if commit:
            user.save()
            profile, _ = UserProfile.objects.get_or_create(user=user)
            profile.role = "psychologist_pending" if account_type in {"psychologist", "priority"} else "member"
            if account_type in {"psychologist", "priority"}:
                profile.phone = self.cleaned_data["phone"]
                profile.priority_requested = account_type == "priority"
            if account_type == "member" and self.cleaned_data.get("research_opt_in"):
                from django.conf import settings
                if settings.RESEARCH_COLLECTION_ENABLED:
                    profile.research_consent_at = timezone.now()
            profile.privacy_accepted_at = timezone.now()
            profile.privacy_version = PRIVACY_VERSION
            profile.credential_verified = False
            profile.save()
            self.save_m2m()
        return user


class SignInForm(AuthenticationForm):
    username = forms.CharField(max_length=254)

    def clean(self):
        identity = self.cleaned_data.get("username", "").strip()
        password = self.cleaned_data.get("password")
        if identity and password:
            UserModel = get_user_model()
            candidates = UserModel.objects.filter(username__iexact=identity)
            if "@" in identity:
                candidates = UserModel.objects.filter(email__iexact=identity)
            if not candidates.exists() and " " in identity:
                parts = identity.split()
                candidates = UserModel.objects.filter(first_name__iexact=parts[0], last_name__iexact=" ".join(parts[1:]))
            for candidate in candidates[:20]:
                self.user_cache = authenticate(self.request, username=candidate.get_username(), password=password)
                if self.user_cache is not None:
                    break
            if self.user_cache is None:
                raise self.get_invalid_login_error()
            self.confirm_login_allowed(self.user_cache)
        return self.cleaned_data


class WeeklyCheckInForm(forms.ModelForm):
    SCALE = [("", "Skip this question"), (1, "1"), (2, "2"), (3, "3"), (4, "4"), (5, "5")]
    mood = forms.TypedChoiceField(choices=SCALE, coerce=lambda x: int(x) if x else None, empty_value=None, required=False)
    stress = forms.TypedChoiceField(choices=SCALE, coerce=lambda x: int(x) if x else None, empty_value=None, required=False)
    exhaustion = forms.TypedChoiceField(choices=SCALE, coerce=lambda x: int(x) if x else None, empty_value=None, required=False)
    detachment = forms.TypedChoiceField(choices=SCALE, coerce=lambda x: int(x) if x else None, empty_value=None, required=False)
    efficacy = forms.TypedChoiceField(choices=SCALE, coerce=lambda x: int(x) if x else None, empty_value=None, required=False)

    class Meta:
        model = WeeklyCheckIn
        fields = ("mood", "stress", "exhaustion", "detachment", "efficacy")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.update({"class": "input-control checkin-scale", "data-skip-option": "1"})

    def clean(self):
        cleaned = super().clean()
        if not any(cleaned.get(field) is not None for field in ("mood", "stress", "exhaustion", "detachment", "efficacy")):
            raise forms.ValidationError("You can skip any question, but please answer at least one if you want to save this check-in.")
        return cleaned


class WorkloadEntryForm(forms.ModelForm):
    class Meta:
        model = WorkloadEntry
        fields = ("shift_date", "shift_type", "duration_hours", "perceived_load", "consecutive_shifts")
        widgets = {"shift_date": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, language="ru", **kwargs):
        super().__init__(*args, **kwargs)
        shift_labels = {
            "ru": [("day", "Дневная"), ("night", "Ночная"), ("mixed", "Смешанная / другая")],
            "en": [("day", "Day"), ("night", "Night"), ("mixed", "Mixed / other")],
            "kk": [("day", "Күндізгі"), ("night", "Түнгі"), ("mixed", "Аралас / басқа")],
        }
        self.fields["shift_type"].choices = shift_labels.get(language, shift_labels["ru"])
        for field in self.fields.values():
            field.widget.attrs.update({"class": "input-control"})

    def clean_duration_hours(self):
        value = self.cleaned_data["duration_hours"]
        if not 1 <= value <= 24:
            raise forms.ValidationError("Enter a shift length from 1 to 24 hours.")
        return value

    def clean_perceived_load(self):
        value = self.cleaned_data["perceived_load"]
        if not 1 <= value <= 5:
            raise forms.ValidationError("Choose a workload rating from 1 to 5.")
        return value

    def clean_consecutive_shifts(self):
        value = self.cleaned_data["consecutive_shifts"]
        if not 1 <= value <= 30:
            raise forms.ValidationError("Enter a value from 1 to 30.")
        return value


class CommunityPostForm(forms.ModelForm):
    agree = forms.BooleanField(required=True, label="I will not share names, patient information, or identifying details.")

    class Meta:
        model = CommunityPost
        fields = ("body",)
        widgets = {"body": forms.Textarea(attrs={"rows": 4, "maxlength": 700})}


class DeleteAccountForm(forms.Form):
    confirm = forms.BooleanField(required=True, label="I understand this permanently deletes my Mindora account and records.")


class JournalEntryForm(forms.ModelForm):
    class Meta:
        model = JournalEntry
        fields = ("title", "body")
        widgets = {"body": forms.Textarea(attrs={"rows": 7, "maxlength": 4000})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["title"].required = False
        self.fields["body"].required = True
        for field in self.fields.values():
            field.widget.attrs.update({"class": "input-control"})
