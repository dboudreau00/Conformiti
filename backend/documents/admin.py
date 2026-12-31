from django.contrib import admin, messages
from django.contrib.admin.actions import delete_selected
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.template.response import TemplateResponse
from django.utils.text import capfirst

from .models import Document, DocumentVersion, Folder, FolderPermission, FormTemplate

# The admin runs none of the API's upload checks (size, type, macros, scanner), so it takes no file; the scanner's
# verdict is read-only there too: clearing quarantined_at would serve a file the scanner matched.
FILE_FIELDS = ("file",)
SCAN_FIELDS = ("scan_status", "scan_signature", "scanned_at", "quarantined_at")


class _Refused(PermissionDenied):
    """A delete the locks refused after the confirmation page passed it (a package sealed in between): shown as an
    admin page with the reason rather than as a bare 403."""


def _refused_page(modeladmin, request, exc):
    """The admin's own page with the reason as an error message. Not a redirect: the audit trail records an admin POST
    answered with one as a change that was saved, and nothing was."""
    modeladmin.message_user(request, str(exc), messages.ERROR)
    context = {**modeladmin.admin_site.each_context(request), "title": "Nothing was deleted",
               "opts": modeladmin.model._meta}
    return TemplateResponse(request, "admin/base_site.html", context, status=409)


def _delete_all_or_nothing(modeladmin, request, queryset):
    """The admin's own "delete selected", in one transaction: a delete refused part way also takes back the log entries
    the action writes before it deletes, and the page says why."""
    try:
        with transaction.atomic():
            return delete_selected(modeladmin, request, queryset)
    except _Refused as exc:
        return _refused_page(modeladmin, request, exc)


class EvidenceDeletes:
    """Deletes in the admin are held to the API's rule: evidence in a sealed or withdrawn audit package stays. It is
    listed as protected on the confirmation page, and the delete itself takes the locks a seal takes
    (``attestations.locking``), so a package sealed between the page and the delete still stops it."""

    refused = ""

    def documents_of(self, objs):
        raise NotImplementedError

    def get_deleted_objects(self, objs, request):
        from attestations.locking import sealed_evidence

        deleted, counts, perms_needed, protected = super().get_deleted_objects(objs, request)
        label = capfirst(Document._meta.verbose_name)
        held = [f"{label}: {document}" for document in
                sealed_evidence(self.documents_of(objs)).order_by("name", "pk")]
        return deleted, counts, perms_needed, [*protected, *held]

    def get_actions(self, request):
        actions = super().get_actions(request)
        if "delete_selected" in actions:
            _func, name, description = actions["delete_selected"]
            actions["delete_selected"] = (_delete_all_or_nothing, name, description)
        return actions

    def delete_view(self, request, object_id, extra_context=None):
        # The admin's delete runs in its own transaction, which the refusal has rolled back by the time it is caught.
        try:
            return super().delete_view(request, object_id, extra_context)
        except _Refused as exc:
            return _refused_page(self, request, exc)

    def locked(self, delete, target):
        from attestations.locking import EvidenceHeld, Interrupted, KeptChanging

        try:
            delete(target)
        except EvidenceHeld:
            raise _Refused(self.refused)
        except (KeptChanging, Interrupted):
            raise _Refused("Someone else changed this at the same moment. Reload and try again.")


class FolderPermissionInline(admin.TabularInline):
    model = FolderPermission
    extra = 0


@admin.register(Folder)
class FolderAdmin(EvidenceDeletes, admin.ModelAdmin):
    list_display = ("name", "parent", "control", "owner", "is_framework_root")
    list_filter = ("is_framework_root",)
    search_fields = ("name",)
    inlines = [FolderPermissionInline]
    refused = "A document in this folder is evidence in a sealed audit package, so the folder cannot be deleted."

    def documents_of(self, objs):
        from attestations.locking import documents_below

        return documents_below([obj.pk for obj in objs])

    def delete_model(self, request, obj):
        from attestations.locking import delete_folder

        self.locked(delete_folder, obj)

    def delete_queryset(self, request, queryset):
        from attestations.locking import delete_folders

        self.locked(delete_folders, queryset)


@admin.register(Document)
class DocumentAdmin(EvidenceDeletes, admin.ModelAdmin):
    list_display = ("name", "folder", "owner", "status", "review_cadence",
                    "next_review_date", "version")
    list_filter = ("status", "review_cadence")
    search_fields = ("name",)
    readonly_fields = FILE_FIELDS + SCAN_FIELDS
    refused = "This document is evidence in a sealed audit package and cannot be deleted."

    def has_add_permission(self, request):
        return False

    def documents_of(self, objs):
        return Document._base_manager.filter(pk__in=[obj.pk for obj in objs])

    def delete_model(self, request, obj):
        from attestations.locking import delete_document

        self.locked(delete_document, obj)

    def delete_queryset(self, request, queryset):
        from attestations.locking import delete_documents

        self.locked(delete_documents, queryset)


@admin.register(DocumentVersion)
class DocumentVersionAdmin(admin.ModelAdmin):
    list_display = ("document", "version", "uploaded_by", "created_at")
    readonly_fields = FILE_FIELDS + SCAN_FIELDS

    def has_add_permission(self, request):
        return False

    # An archived version holds the bytes a sealed package pinned: nothing in the product deletes one.
    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(FolderPermission)


@admin.register(FormTemplate)
class FormTemplateAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "created_at")
    readonly_fields = FILE_FIELDS + SCAN_FIELDS

    def has_add_permission(self, request):
        return False
