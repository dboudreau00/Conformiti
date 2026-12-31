from django.contrib import admin

from accounts.admin import SavesOnlyWhatChanged

from .models import CalendarEvent


# Only what was changed on the page: a whole save would write back a completion or a date set since it was opened.
@admin.register(CalendarEvent)
class CalendarEventAdmin(SavesOnlyWhatChanged, admin.ModelAdmin):
    list_display = ("date", "title", "event_type", "assignee", "completed")
    list_filter = ("event_type", "completed")
    search_fields = ("title",)
