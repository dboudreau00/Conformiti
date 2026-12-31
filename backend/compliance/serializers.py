import logging

from django.utils import timezone
from rest_framework import serializers

from . import scoring
from config.saving import save_changed
from accounts.tenancy import CurrentWorkspaceDefault
from documents.serializers import PersonNameField, visible_folder_path

from .models import Control, ControlCategory, ControlEvidence, ControlMapping, Framework

logger = logging.getLogger(__name__)


class ControlSerializer(serializers.ModelSerializer):
    framework = serializers.CharField(source="category.framework.name", read_only=True)
    framework_key = serializers.CharField(source="category.framework.key", read_only=True)
    category_name = serializers.CharField(source="category.name", read_only=True)
    owner_name = PersonNameField("owner")
    evidence_count = serializers.SerializerMethodField()
    readiness_score = serializers.SerializerMethodField()
    readiness_band = serializers.SerializerMethodField()
    readiness_band_label = serializers.SerializerMethodField()
    last_tested_by_name = PersonNameField("last_tested_by")

    class Meta:
        model = Control
        fields = [
            "id", "control_id", "title", "objective", "status", "owner",
            "owner_name", "category", "category_name", "framework", "framework_key",
            "evidence_count", "last_tested_on", "test_interval_days",
            "last_tested_by_name", "last_tested_recorded_at",
            "readiness_score", "readiness_band", "readiness_band_label",
        ]
        read_only_fields = ["control_id", "title", "objective", "category",
                            "last_tested_by_name", "last_tested_recorded_at"]

    def _readiness(self, obj):
        cached = getattr(obj, "_readiness_cache", None)
        if cached is None:
            request = self.context.get("request")
            cached = scoring.score_control(obj, request.user if request else None)
            obj._readiness_cache = cached
        return cached

    def get_readiness_score(self, obj):
        return self._readiness(obj)["score"]

    def get_readiness_band(self, obj):
        return self._readiness(obj)["band"]

    def get_readiness_band_label(self, obj):
        return self._readiness(obj)["band_label"]

    def validate_last_tested_on(self, value):
        if value and value > timezone.localdate():
            raise serializers.ValidationError("A test date cannot be in the future.")
        return value

    def validate_test_interval_days(self, value):
        if value is not None and not (1 <= value <= 3650):
            raise serializers.ValidationError("Choose an interval between 1 and 3650 days.")
        return value

    def update(self, instance, validated_data):
        """Stamp who recorded a test and when, and audit it: the middleware logs field names only."""
        recording = ("last_tested_on" in validated_data
                     and validated_data["last_tested_on"] != instance.last_tested_on)
        previous = instance.last_tested_on
        if recording:
            request = self.context.get("request")
            validated_data["last_tested_by"] = getattr(request, "user", None)
            validated_data["last_tested_recorded_at"] = timezone.now()
        # Only the fields this request changes: a whole save writes every other field back as this copy read it,
        # undoing a status or an owner another person set in between. Who recorded the test goes with the date.
        keep = ("last_tested_by", "last_tested_recorded_at") if recording else ()
        control = save_changed(instance, validated_data, keep=keep)
        if recording:
            self._audit_test(control, previous)
        return control

    def _audit_test(self, control, previous):
        from audit.events import write_entry
        from audit.middleware import _client_ip

        request = self.context.get("request")
        if request is None:
            return
        try:
            # In a savepoint of its own (write_entry): a failed entry must not take the saved date with it.
            write_entry(
                user=request.user if request.user.is_authenticated else None,
                action="update", object_type="controls", object_id=str(control.pk),
                detail=f"{control.control_id}: last test date changed from {previous or 'never'} "
                       f"to {control.last_tested_on}"[:255],
                ip_address=_client_ip(request),
            )
        except Exception:  # logging must not block the write, but the miss is reported
            logger.exception("Could not record the test date change on control %s", control.pk)

    def get_evidence_count(self, obj):
        """Prefer the view's visibility-filtered annotation; the fallback counts only folders the requester can see."""
        annotated = getattr(obj, "evidence_count", None)
        if annotated is not None:
            return annotated
        request = self.context.get("request")
        qs = obj.evidence_links.all()
        if request is not None:
            from documents.access import accessible_folder_ids
            qs = qs.filter(document__folder_id__in=accessible_folder_ids(request.user))
        return qs.count()


class ControlRefSerializer(serializers.ModelSerializer):
    """A control without scored fields: the crosswalk nests controls over every mapping, and scoring costs queries."""
    framework_key = serializers.CharField(source="category.framework.key", read_only=True)
    framework = serializers.CharField(source="category.framework.name", read_only=True)

    class Meta:
        model = Control
        fields = ["id", "control_id", "title", "status", "framework", "framework_key"]


class ControlEvidenceSerializer(serializers.ModelSerializer):
    document_name = serializers.CharField(source="document.name", read_only=True)
    document_status = serializers.CharField(source="document.status", read_only=True)
    folder_path = serializers.SerializerMethodField()
    control_label = serializers.CharField(source="control.control_id", read_only=True)
    control_title = serializers.CharField(source="control.title", read_only=True)
    framework_key = serializers.CharField(source="control.category.framework.key", read_only=True)
    framework_name = serializers.CharField(source="control.category.framework.name", read_only=True)
    linked_by_name = PersonNameField("linked_by")
    can_unlink = serializers.SerializerMethodField()

    class Meta:
        model = ControlEvidence
        fields = [
            "id", "control", "document", "note", "created_at",
            "document_name", "document_status", "folder_path",
            "control_label", "control_title", "framework_key", "framework_name",
            "linked_by_name", "can_unlink",
        ]
        read_only_fields = ["created_at"]

    def __init__(self, *args, **kwargs):
        """On a write, a document the caller cannot see counts as a missing id: a 403, or the "already linked" answer of
        the uniqueness check, would say that it exists and which controls it is evidence for."""
        super().__init__(*args, **kwargs)
        from documents.access import scope_document_field

        scope_document_field(self)

    def get_folder_path(self, obj):
        # Clipped like the documents' own paths, so a parent folder the caller cannot see is never named.
        return visible_folder_path(obj.document.folder, self.context)

    def get_can_unlink(self, obj):
        request = self.context.get("request")
        if request is None or not request.user.is_authenticated:
            return False
        user = request.user
        return bool(user.can_manage_frameworks or obj.document.folder.can_edit(user))


class ControlCategorySerializer(serializers.ModelSerializer):
    control_count = serializers.SerializerMethodField()

    class Meta:
        model = ControlCategory
        fields = ["id", "key", "name", "order", "control_count"]

    def get_control_count(self, obj):
        """The list's annotation, else a count of its own (a framework just created or changed)."""
        annotated = getattr(obj, "n_controls", None)
        return annotated if annotated is not None else obj.controls.count()


class FrameworkSerializer(serializers.ModelSerializer):
    categories = ControlCategorySerializer(many=True, read_only=True)
    control_count = serializers.SerializerMethodField()
    implemented_count = serializers.SerializerMethodField()
    workspace = serializers.HiddenField(default=CurrentWorkspaceDefault())

    class Meta:
        model = Framework
        fields = [
            "id", "key", "name", "version", "authority", "description",
            "categories", "control_count", "implemented_count", "workspace",
        ]

    def validate_key(self, value):
        # Seeding finds a framework by its key: a renamed one is seeded again beside it at the next boot.
        if self.instance is not None and value != self.instance.key:
            raise serializers.ValidationError("A framework's key cannot be changed.")
        return value

    def update(self, instance, validated_data):
        # Only what this request changes: a whole save writes every other field back as this copy read it.
        return save_changed(instance, validated_data)

    def get_control_count(self, obj):
        annotated = getattr(obj, "n_controls", None)
        if annotated is not None:
            return annotated
        return Control.objects.filter(category__framework=obj).count()

    def get_implemented_count(self, obj):
        annotated = getattr(obj, "n_implemented", None)
        if annotated is not None:
            return annotated
        return Control.objects.filter(
            category__framework=obj, status=Control.Status.IMPLEMENTED
        ).count()


class ControlMappingSerializer(serializers.ModelSerializer):
    controls = ControlRefSerializer(many=True, read_only=True)

    class Meta:
        model = ControlMapping
        fields = ["id", "theme", "controls"]
