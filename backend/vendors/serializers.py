from django.utils import timezone
from rest_framework import serializers

from accounts.tenancy import CurrentWorkspaceDefault
from config.saving import save_changed
from documents.serializers import PersonNameField

from .models import (
    DEFAULT_QUESTIONNAIRE, QuestionnaireInvite, SharedResponsibility, Vendor, VendorAssessment,
)
from .questionnaire import validate_answers


class QuestionnaireInviteSerializer(serializers.ModelSerializer):
    status = serializers.CharField(read_only=True)
    vendor_name = serializers.CharField(source="vendor.name", read_only=True)
    assessment_result = serializers.CharField(source="assessment.result", read_only=True, default=None)

    class Meta:
        model = QuestionnaireInvite
        # token_hash is deliberately absent: the link is returned once, by the send action.
        fields = [
            "id", "vendor", "vendor_name", "sent_to", "message", "sent_by_name", "sent_at",
            "email_sent", "expires_at", "opened_at", "saved_at", "submitted_at",
            "respondent_name", "respondent_title", "assessment", "assessment_result",
            "revoked_at", "status",
        ]
        read_only_fields = fields


class VendorAssessmentSerializer(serializers.ModelSerializer):
    kind_display = serializers.CharField(source="get_kind_display", read_only=True)
    result_display = serializers.CharField(source="get_result_display", read_only=True)
    document_name = serializers.CharField(source="document.name", read_only=True, default=None)
    reviewed_by_name = PersonNameField("reviewed_by")
    is_expired = serializers.BooleanField(read_only=True)

    class Meta:
        model = VendorAssessment
        fields = [
            "id", "vendor", "kind", "kind_display", "title", "period_start", "period_end",
            "issued_at", "expires_at", "result", "result_display", "document", "document_name",
            "answers", "findings", "reviewed_by", "reviewed_by_name", "is_expired",
            "created_at", "updated_at",
        ]
        read_only_fields = ["reviewed_by"]

    def _merged(self, attrs, field):
        """The value the row will hold: the request's, else the stored one, so a PATCH of one date is checked against
        the other."""
        return attrs[field] if field in attrs else getattr(self.instance, field, None)

    def validate(self, attrs):
        self.check_dates(lambda field: self._merged(attrs, field))
        return attrs

    @staticmethod
    def check_dates(value_of):
        """The two date rules, on the values the row will hold (``value_of(field)``). Run again by the view on the row
        as it stands under its lock, since an edit writes only what it changes: two edits of the two ends of a period
        must not combine into one that ends before it starts."""
        start, end = value_of("period_start"), value_of("period_end")
        if start and end and end < start:
            raise serializers.ValidationError({"period_end": "The period cannot end before it starts."})
        issued, expires = value_of("issued_at"), value_of("expires_at")
        if issued and expires and expires < issued:
            raise serializers.ValidationError({"expires_at": "Cannot expire before it was issued."})

    def validate_vendor(self, vendor):
        """An assessment cannot be re-pointed at another vendor: that would move a SOC report or its questionnaire."""
        if self.instance is not None and vendor != self.instance.vendor:
            raise serializers.ValidationError("An assessment cannot be moved to another vendor.")
        return vendor

    def validate_answers(self, value):
        try:
            return validate_answers(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

    def update(self, instance, validated_data):
        # Not the reminder stamp it read (bridge_reminded_at): one written by the morning scan meanwhile would be wiped,
        # and the vendor chased again for the same lapse. The reviewer the view names is written even when it is the
        # one that was read: whoever saved last is who reviewed it.
        return save_changed(instance, validated_data, keep=("reviewed_by",))

    def validate_document(self, doc):
        """The document must be visible to the caller, or an assessment can name documents behind folder permissions."""
        if doc is None:
            return doc
        if doc.folder_id not in self._visible_folders():
            # Word it exactly as the field does for a missing id, so a hidden id is not told apart from an absent one.
            message = self.fields["document"].error_messages["does_not_exist"].format(pk_value=doc.pk)
            raise serializers.ValidationError(message, code="does_not_exist")
        return doc

    def _visible_folders(self):
        visible = self.context.get("visible_folders")
        if visible is None:
            from documents.access import accessible_folder_ids
            request = self.context.get("request")
            visible = accessible_folder_ids(request.user) if request is not None else set()
            self.context["visible_folders"] = visible
        return visible

    def to_representation(self, instance):
        """The same rule on the way out: a reader who cannot open the folder learns a copy is filed, not which."""
        data = super().to_representation(instance)
        hidden = bool(instance.document_id) and instance.document.folder_id not in self._visible_folders()
        if hidden:
            data["document"] = None
            data["document_name"] = None
        data["document_hidden"] = hidden
        return data


class VendorSerializer(serializers.ModelSerializer):
    workspace = serializers.HiddenField(default=CurrentWorkspaceDefault())
    owner_name = PersonNameField("owner")
    tier_display = serializers.CharField(source="get_tier_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    assurance = serializers.SerializerMethodField()
    risk_rating = serializers.SerializerMethodField()
    assessment_count = serializers.SerializerMethodField()
    control_count = serializers.SerializerMethodField()
    open_risk_count = serializers.SerializerMethodField()
    is_review_overdue = serializers.SerializerMethodField()

    class Meta:
        model = Vendor
        fields = [
            "id", "name", "category", "website", "contact_name", "contact_email",
            "tier", "tier_display", "status", "status_display", "data_handled", "services",
            "owner", "owner_name", "review_cadence", "last_reviewed", "next_review_date",
            "is_review_overdue", "notes", "assurance", "risk_rating", "assessment_count",
            "control_count", "open_risk_count", "matrix_layout", "created_by", "created_at", "updated_at",
            "workspace",
        ]
        # last_reviewed is set by Mark reviewed only (VendorViewSet.mark_reviewed): typed in, it would record a review
        # nobody marked and move the next review date with it.
        read_only_fields = ["created_by", "last_reviewed", "next_review_date", "matrix_layout"]

    def get_assurance(self, obj):
        return obj.assurance()

    def get_risk_rating(self, obj):
        return obj.risk_rating()

    # The view annotates these; the fallbacks cover a bare instance (a management command, a test).
    def get_assessment_count(self, obj):
        n = getattr(obj, "n_assessments", None)
        return n if n is not None else obj.assessments.count()

    def get_control_count(self, obj):
        n = getattr(obj, "n_controls", None)
        return n if n is not None else obj.shared_responsibilities.values("control_id").distinct().count()

    def get_open_risk_count(self, obj):
        n = getattr(obj, "n_open_risks", None)
        return n if n is not None else obj.risks.filter(status__in=("open", "mitigating")).count()

    def get_is_review_overdue(self, obj):
        return bool(obj.next_review_date and obj.next_review_date < timezone.localdate())

    def validate_website(self, value):
        if value and not value.lower().startswith("https://"):
            raise serializers.ValidationError("Use an https:// address.")
        return value

    def update(self, instance, validated_data):
        # Not the review dates or the matrix layout it read: a review marked or a matrix imported meanwhile stays.
        return save_changed(instance, validated_data)


class VendorDetailSerializer(VendorSerializer):
    assessments = VendorAssessmentSerializer(many=True, read_only=True)
    questionnaire = serializers.SerializerMethodField()
    questionnaire_invites = serializers.SerializerMethodField()

    class Meta(VendorSerializer.Meta):
        fields = VendorSerializer.Meta.fields + ["assessments", "questionnaire", "questionnaire_invites"]

    def get_questionnaire(self, obj):
        return DEFAULT_QUESTIONNAIRE

    def get_questionnaire_invites(self, obj):
        rows = obj.questionnaire_invites.select_related("sent_by", "assessment")[:10]
        return QuestionnaireInviteSerializer(rows, many=True).data


class SharedResponsibilitySerializer(serializers.ModelSerializer):
    control_label = serializers.CharField(source="control.control_id", read_only=True)
    control_title = serializers.CharField(source="control.title", read_only=True)
    responsibility_display = serializers.CharField(source="get_responsibility_display", read_only=True)
    updated_by_name = PersonNameField("updated_by")

    class Meta:
        model = SharedResponsibility
        fields = [
            "id", "vendor", "control", "control_label", "control_title",
            "responsibility", "responsibility_display",
            "provider_statement", "customer_statement", "source",
            "updated_by_name", "updated_at",
        ]
        read_only_fields = ["source"]

    def update(self, instance, validated_data):
        # No route writes through this serializer today; if one does, it saves only what the request changes.
        return save_changed(instance, validated_data)
