from django.db import transaction
from rest_framework import serializers
from rest_framework.exceptions import NotFound

from config.saving import drop_unchanged, save_changed
from documents.access import accessible_folder_ids
from documents.serializers import PersonNameField

from .models import CalendarEvent


class CalendarEventSerializer(serializers.ModelSerializer):
    assignee_name = PersonNameField("assignee")

    class Meta:
        model = CalendarEvent
        fields = [
            "id", "title", "event_type", "date", "end_date", "all_day",
            "description", "document", "control", "framework", "assignee",
            "assignee_name", "completed", "created_by", "created_at",
        ]
        read_only_fields = ["created_by"]

    def __init__(self, *args, **kwargs):
        """On a write, a document the caller cannot see counts as a missing id, except the one the event already links:
        saving an event back must not need access to it."""
        super().__init__(*args, **kwargs)
        from documents.access import scope_document_field

        scope_document_field(self, keep=getattr(self.instance, "document_id", None))

    def update(self, instance, validated_data):
        """Only the fields this request sets: a whole save writes every other field back as this copy read it, undoing
        a completion or a new date another person saved in between. A change of either date is checked again against
        the event as it stands, held until this edit commits, so two edits cannot leave it ending before it starts."""
        # Against the copy this request read, before any fresh one: a date sent back as it was read is no change.
        drop_unchanged(instance, validated_data)
        if not {"date", "end_date"} & set(validated_data):
            return save_changed(instance, validated_data)
        with transaction.atomic():
            current = CalendarEvent.objects.select_for_update(no_key=True).filter(pk=instance.pk).first()
            if current is None:
                raise NotFound()
            self._check_dates(validated_data.get("date", current.date),
                              validated_data.get("end_date", current.end_date))
            return save_changed(current, validated_data)

    def validate(self, attrs):
        self._check_dates(attrs.get("date", getattr(self.instance, "date", None)),
                          attrs.get("end_date", getattr(self.instance, "end_date", None)))
        return attrs

    @staticmethod
    def _check_dates(start, end):
        if start and end and end < start:
            raise serializers.ValidationError({"end_date": "The end date is before the start date."})

    def to_representation(self, instance):
        """Withhold a linked document the reader cannot open, as the feed does. Writes still accept the id."""
        data = super().to_representation(instance)
        if instance.document_id is not None:
            visible = self._visible_folders()
            if visible is not None and instance.document.folder_id not in visible:
                data["document"] = None
        return data

    def _visible_folders(self):
        """The reader's folder ids, computed once per request through the shared serializer context."""
        request = self.context.get("request")
        if request is None:
            return None
        if "_visible_folder_ids" not in self.context:
            self.context["_visible_folder_ids"] = accessible_folder_ids(request.user)
        return self.context["_visible_folder_ids"]
