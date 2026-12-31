from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import APIException

from accounts.tenancy import CurrentWorkspaceDefault
from config.saving import save_changed
from documents.serializers import PersonNameField

from .models import (
    AccessReview,
    AccessReviewItem,
    ChampionGroup,
    GroupMember,
    MeetingMinute,
    MeetingSeries,
)


class ReviewIsCompleted(APIException):
    """The one refusal a completed review gives, from a serializer or a view, so both answer ``{"detail": ...}``."""
    status_code = 400
    default_detail = "This review is completed and read-only."
    default_code = "review_completed"


class AccessReviewItemSerializer(serializers.ModelSerializer):
    decided_by_name = PersonNameField("decided_by")

    class Meta:
        model = AccessReviewItem
        fields = [
            "id", "review", "user", "username", "full_name", "email", "job_title",
            "role_name", "is_active", "last_login", "folder_grants", "capabilities",
            "decision", "decision_notes", "decided_by", "decided_by_name", "decided_at",
        ]
        read_only_fields = [
            "review", "user", "username", "full_name", "email", "job_title",
            "role_name", "is_active", "last_login", "folder_grants", "capabilities",
            "decided_by", "decided_at",
        ]

    def validate(self, attrs):
        if self.instance and self.instance.review.status == AccessReview.Status.COMPLETED:
            raise ReviewIsCompleted()
        return attrs

    def update(self, instance, validated_data):
        request = self.context.get("request")
        new_decision = validated_data.get("decision", instance.decision)
        if new_decision != instance.decision:
            if new_decision == AccessReviewItem.Decision.PENDING:
                validated_data["decided_by"] = None
                validated_data["decided_at"] = None
            else:
                validated_data["decided_by"] = request.user if request else None
                validated_data["decided_at"] = timezone.now()
        return super().update(instance, validated_data)


class AccessReviewSerializer(serializers.ModelSerializer):
    created_by_name = PersonNameField("created_by")
    item_count = serializers.SerializerMethodField()
    decided_count = serializers.SerializerMethodField()

    class Meta:
        model = AccessReview
        fields = [
            "id", "name", "status", "notes", "created_by", "created_by_name",
            "created_at", "completed_at", "item_count", "decided_count",
        ]
        read_only_fields = ["status", "created_by", "completed_at"]

    def validate(self, attrs):
        # A completed review is evidence: its name and notes are locked, like its rows.
        if self.instance and self.instance.status == AccessReview.Status.COMPLETED:
            raise ReviewIsCompleted()
        return attrs

    def get_item_count(self, obj):
        return obj.items.count()

    def get_decided_count(self, obj):
        return obj.items.exclude(decision=AccessReviewItem.Decision.PENDING).count()


class MeetingMinuteSerializer(serializers.ModelSerializer):
    created_by_name = PersonNameField("created_by")
    # Write-only: a serialized storage URL would be an unauthenticated second route to the bytes.
    file = serializers.FileField(required=False, allow_null=True, write_only=True)
    download_url = serializers.SerializerMethodField()

    def validate_file(self, value):
        from documents.uploads import validate_upload
        return validate_upload(value)

    def get_download_url(self, obj):
        return f"/meeting-minutes/{obj.pk}/download/" if obj.file else None

    def update(self, instance, validated_data):
        # An edit of the notes must not lift a quarantine the scanner recorded meanwhile (documents.monitor).
        return save_changed(instance, validated_data)

    class Meta:
        model = MeetingMinute
        fields = [
            "id", "series", "date", "title", "attendees", "notes", "file", "download_url",
            "created_by", "created_by_name", "created_at",
        ]
        read_only_fields = ["created_by"]


class MeetingSeriesSerializer(serializers.ModelSerializer):
    workspace = serializers.HiddenField(default=CurrentWorkspaceDefault())
    owner_name = PersonNameField("owner")
    held_this_year = serializers.SerializerMethodField()
    expected_to_date = serializers.SerializerMethodField()
    cadence_status = serializers.SerializerMethodField()

    class Meta:
        model = MeetingSeries
        fields = [
            "id", "name", "description", "required_per_year", "owner", "owner_name",
            "active", "held_this_year", "expected_to_date", "cadence_status", "created_at",
            "workspace",
        ]
        # The model accepts 0 (reads as "complete" at once) up to 32767: the API allows once a year through weekly.
        extra_kwargs = {"required_per_year": {"min_value": 1, "max_value": 52}}

    def _held(self, obj):
        return obj.minutes.filter(date__year=timezone.localdate().year).count()

    def get_held_this_year(self, obj):
        return self._held(obj)

    def get_expected_to_date(self, obj):
        return obj.expected_to_date(timezone.localdate())

    def get_cadence_status(self, obj):
        held = self._held(obj)
        if held >= obj.required_per_year:
            return "complete"
        return "on_track" if held >= self.get_expected_to_date(obj) else "behind"

    def update(self, instance, validated_data):
        # Only what this request changes (config.saving): not a cadence, owner or active flag set meanwhile.
        return save_changed(instance, validated_data)


class GroupMemberSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source="user.get_full_name", read_only=True, default="")
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = GroupMember
        fields = ["id", "group", "user", "user_name", "username", "department", "note", "added_at"]

    def update(self, instance, validated_data):
        # Only what this request changes (config.saving): not a department set meanwhile.
        return save_changed(instance, validated_data)


class ChampionGroupSerializer(serializers.ModelSerializer):
    workspace = serializers.HiddenField(default=CurrentWorkspaceDefault())
    owner_name = PersonNameField("owner")
    member_count = serializers.IntegerField(source="members.count", read_only=True)

    class Meta:
        model = ChampionGroup
        fields = ["id", "name", "purpose", "owner", "owner_name", "member_count", "created_at", "workspace"]

    def update(self, instance, validated_data):
        # Only what this request changes (config.saving): not an owner set meanwhile.
        return save_changed(instance, validated_data)


from .models import Risk, RiskNote  # noqa: E402


class RiskNoteSerializer(serializers.ModelSerializer):
    author_name = PersonNameField("author")

    class Meta:
        model = RiskNote
        fields = ["id", "risk", "text", "author", "author_name", "created_at"]
        read_only_fields = ["author", "created_at"]


class RiskSerializer(serializers.ModelSerializer):
    owner_name = PersonNameField("owner")
    created_by_name = PersonNameField("created_by")
    control_label = serializers.CharField(source="control.control_id", read_only=True, default=None)
    control_framework = serializers.CharField(
        source="control.category.framework.key", read_only=True, default=None
    )
    vendor_name = serializers.CharField(source="vendor.name", read_only=True, default=None)
    score = serializers.IntegerField(read_only=True)
    rating = serializers.CharField(read_only=True)
    is_overdue = serializers.BooleanField(read_only=True)
    note_count = serializers.SerializerMethodField()

    class Meta:
        model = Risk
        fields = [
            "id", "title", "description", "risk_type", "status", "treatment",
            "likelihood", "impact", "score", "rating",
            "owner", "owner_name", "control", "control_label", "control_framework",
            "vendor", "vendor_name",
            "due_date", "identified_on", "is_overdue",
            "jira_key", "mitigation_plan", "note_count",
            "created_by", "created_by_name", "created_at", "updated_at", "closed_at",
        ]
        read_only_fields = ["created_by", "created_at", "updated_at", "closed_at"]
        extra_kwargs = {
            "likelihood": {"min_value": 1, "max_value": 5},
            "impact": {"min_value": 1, "max_value": 5},
        }

    # What a risk's owner may change without being a framework manager: remediation only. Ownership, rating and
    # treatment stay with managers (RiskPermission lets the owner through to here).
    OWNER_EDITABLE = {"status", "mitigation_plan", "due_date", "jira_key"}

    def validate(self, attrs):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if self.instance is not None and user is not None and not user.can_manage_frameworks:
            changed = sorted(
                name for name, value in attrs.items()
                if name not in self.OWNER_EDITABLE and getattr(self.instance, name) != value
            )
            if changed:
                raise serializers.ValidationError({
                    name: "Only a framework manager can change this." for name in changed
                })
        return attrs

    def get_note_count(self, obj):
        annotated = getattr(obj, "note_count", None)
        return annotated if annotated is not None else obj.notes.count()

    def update(self, instance, validated_data):
        # The status and closed_at go together: whenever this request writes a status (one other than the status it
        # read), it writes the closed_at that goes with it, so an edit that crossed a close or a reopen made meanwhile
        # cannot leave an open risk with a close date or a closed one without. A status sent as it was read is no
        # change and touches neither (save_changed).
        keep = ()
        if "status" in validated_data and validated_data["status"] != instance.status:
            validated_data["closed_at"] = timezone.now() if validated_data["status"] == Risk.Status.CLOSED else None
            # Written even when it equals what was read: a close made meanwhile set it.
            keep = ("closed_at",)
        # The fields this request changes: the owner and a manager edit different ones, and neither writes back the
        # other's.
        return save_changed(instance, validated_data, keep=keep)
