from urllib.parse import urlsplit

from django.contrib import admin

from accounts.admin import SavesOnlyWhatChanged

from .models import JiraBoard, JiraIntegration


@admin.register(JiraIntegration)
class JiraIntegrationAdmin(SavesOnlyWhatChanged, admin.ModelAdmin):
    list_display = ["base_url", "email", "enabled", "updated_at"]
    # The field decrypts on access, so a default form would show the token in plain text: set it through the API.
    exclude = ["api_token"]

    def save_model(self, request, obj, form, change):
        """Only what was changed on the page, as on the user pages. The saved token was issued for one host: moving the
        address to another host clears it and turns the connection off, as the API does, or the next request would
        send it to the new host."""
        if change and "base_url" in form.changed_data:
            stored = JiraIntegration.objects.filter(pk=obj.pk).values_list("base_url", flat=True).first() or ""
            if urlsplit(obj.base_url or "").netloc.lower() != urlsplit(stored).netloc.lower():
                obj.api_token = ""
                obj.enabled = False
                obj.save(update_fields=self.fields_to_save(obj, [*form.changed_data, "api_token", "enabled"]))
                return
        super().save_model(request, obj, form, change)


@admin.register(JiraBoard)
class JiraBoardAdmin(admin.ModelAdmin):
    list_display = ["name", "board_id", "created_at"]
