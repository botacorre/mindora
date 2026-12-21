from django.apps import AppConfig


class SupportConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "support"

    def ready(self):
        from django.contrib.auth import get_user_model
        from django.db.models.signals import post_save
        from .models import UserProfile

        def ensure_profile(sender, instance, created, **kwargs):
            UserProfile.objects.get_or_create(user=instance)

        post_save.connect(ensure_profile, sender=get_user_model(), dispatch_uid="support.ensure_user_profile")
