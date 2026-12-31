"""Saving only what a request changes. Shared by every app's serializers; ``documents.serializers`` re-exports these
names for the imports that already go through it."""
from django.core.exceptions import FieldDoesNotExist
from django.db import DatabaseError, models, transaction
from rest_framework.exceptions import APIException, NotFound


class Conflict(APIException):
    status_code = 409
    default_detail = "Someone else changed this at the same moment. Reload and try again."
    default_code = "conflict"


class _Swallowed(Exception):
    """Code run by the save (a signal receiver) caught a database error, so the save cannot be committed."""


def _unchanged(instance, name, value):
    """Whether ``value`` is what the copy that was read already holds for ``name``. A file is never the same: an upload
    is new bytes whatever it is called."""
    try:
        field = instance._meta.get_field(name)
    except FieldDoesNotExist:
        return False
    if isinstance(field, models.FileField) or not getattr(field, "concrete", False):
        return False
    if field.many_to_one or field.one_to_one:
        return getattr(instance, field.attname) == (value.pk if value is not None else None)
    return getattr(instance, field.attname) == value


def changes(instance, validated_data, keep=()):
    """``validated_data`` less what ``instance`` (the copy that was read) already holds: what the request changes.
    Names in ``keep`` stay whatever they hold: a value derived from another change is written with it."""
    return {name: value for name, value in validated_data.items()
            if name != "workspace" and (name in keep or not _unchanged(instance, name, value))}


def drop_unchanged(read, validated_data, keep=()):
    """Remove from ``validated_data``, in place, what ``read`` (the copy the request read) already held, and return it.
    For an update that re-reads its row under a lock before saving: compared with the fresh row, a value sent back as
    it was read would look like a change and overwrite what another writer committed meanwhile. Run it before the
    fresh row is swapped in; ``save_changed`` on the fresh row then writes only what is left. ``keep``: as for
    :func:`changes`."""
    kept = changes(read, validated_data, keep)
    for name in [name for name in validated_data if name not in kept]:
        del validated_data[name]
    return validated_data


def save_changed(instance, validated_data, keep=()):
    """A serializer's ``update`` that writes only the fields the request changes, and the row's ``auto_now`` stamp. A
    full save writes every other column back as this copy read it, undoing what another writer committed meanwhile: a
    new version's file, a scanner's quarantine, a move that a rename would put back (and so close a folder loop). A
    field sent with the value that was read is not a change either: a form that sends every field back must not undo a
    move, a new owner or a status set meanwhile, nor skip the checks a real change of it takes. For serializers with no
    writable nested or many-to-many field. The workspace is never rewritten. A row deleted meanwhile is a 404.
    ``keep``: as for :func:`changes`."""
    changed = changes(instance, validated_data, keep)
    fields = list(changed)
    for name, value in changed.items():
        setattr(instance, name, value)
    stamps = [f.name for f in instance._meta.concrete_fields if getattr(f, "auto_now", False) and f.name not in fields]
    if not fields and not stamps:
        return instance
    try:
        # A savepoint, so the refusal below leaves a surrounding transaction usable.
        with transaction.atomic():
            instance.save(update_fields=[*fields, *stamps])
            # The savepoint would otherwise roll back at its end with no error, and the response describe a change
            # that was never saved.
            if transaction.get_connection().needs_rollback:
                raise _Swallowed
    except _Swallowed:
        raise Conflict()
    except DatabaseError:
        # "Did not affect any rows": the row was deleted after it was read. Saving it whole would have put it back.
        if not type(instance)._base_manager.filter(pk=instance.pk).exists():
            raise NotFound()
        raise
    return instance
