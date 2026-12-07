from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import User
from .models import CommunityPost


admin.site.unregister(User)


@admin.register(User)
class MindoraUserAdmin(UserAdmin):
    # The admin can manage account access, but personal wellbeing records are
    # intentionally not registered in Django Admin.
    pass


@admin.register(CommunityPost)
class CommunityPostAdmin(admin.ModelAdmin):
    list_display = ("alias", "status", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("alias", "body")
    actions = ("approve_posts", "hide_posts")

    @admin.action(description="Approve selected posts")
    def approve_posts(self, request, queryset):
        queryset.update(status="approved")

    @admin.action(description="Hide selected posts")
    def hide_posts(self, request, queryset):
        queryset.update(status="hidden")




