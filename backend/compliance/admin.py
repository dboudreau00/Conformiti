from django.contrib import admin

from accounts.admin import SavesOnlyWhatChanged, SavesOnlyWhatChangedInline

from .models import Control, ControlCategory, ControlMapping, Framework


# The category page's control rows: a whole save would write back a status or an owner set since it was opened.
class ControlInline(SavesOnlyWhatChangedInline, admin.TabularInline):
    model = Control
    extra = 0
    fields = ("control_id", "title", "status", "owner")


@admin.register(Framework)
class FrameworkAdmin(admin.ModelAdmin):
    list_display = ("name", "version", "authority")


@admin.register(ControlCategory)
class ControlCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "framework", "order")
    list_filter = ("framework",)
    inlines = [ControlInline]


# Only what was changed on the page: a whole save would write back a status or an owner set since it was opened.
@admin.register(Control)
class ControlAdmin(SavesOnlyWhatChanged, admin.ModelAdmin):
    list_display = ("control_id", "title", "category", "status", "owner")
    list_filter = ("status", "category__framework")
    search_fields = ("control_id", "title")


admin.site.register(ControlMapping)
