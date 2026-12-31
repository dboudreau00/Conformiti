"""The lock order sealing shares with every delete of evidence, so a package that seals keeps every pin it sealed.

A package becomes sealed only under its own row lock (``views.lock_open``), and a pin loses its document only when the
document is deleted. A delete therefore holds, in this order and each in ascending id order:

1. the packages that pin a document it would take,
2. the folders it would take (a folder delete),
3. the rows that point at the documents it would take (``_hold_referrers``),
4. the documents it would take,

and reads again, holding them, which packages pin those documents. It goes ahead only when every one is a draft it
holds. Sealing holds its package first and never a folder or a document after it, so the two never wait on each other in
a circle. Whichever commits first decides: a delete that wins leaves its pins with no document, which the seal reads
under its lock and refuses, and a seal that wins is what the delete reads once it holds the package, so the delete is
refused.

Holding the documents keeps a new pin from committing behind that read (its foreign-key check waits for the document),
and holding the folders keeps anything from being moved in: a move holds its destination before the row it moves
(``hold_folders``, then ``hold_documents``), as a delete holds folders before documents.

The rows that point at a document come before it because the cascade writes them first, and code that holds one of
them and then its document (an approval decision, an accepted evidence request, a signed copy being filed) must find the
delete waiting for that row, not holding the document while it waits. The same goes among those rows: one that points
at another row the delete locks comes first (``_referrers``). Django declares its foreign keys deferred, so they are
checked as a transaction commits, after everything else it holds: code that writes such a row (an acknowledgement of
an archived version, a campaign document linked to it) only then asks for the row it points at.

Packages come first, so which ones a delete needs is read before it holds anything. When the read under the locks finds
one the first read missed, the transaction is rolled back and the delete starts again.

A delete's own reads use the base managers: the cascade it runs is not scoped to the workspace either, and a check that
saw less than the cascade would miss a pin the cascade detaches.
"""
from django.db import transaction
from django.db.models import DO_NOTHING
from django.db.models.deletion import get_candidate_relations_to_delete
from django.http import Http404

from documents.models import Document, Folder

from .models import EvidencePackage, PackageEvidence

ATTEMPTS = 3


class EvidenceHeld(Exception):
    """The delete would take a document out of a sealed or withdrawn package."""


class KeptChanging(Exception):
    """What the delete would take changed under it on every attempt."""


class Interrupted(Exception):
    """Code run by the delete caught a database error, so the transaction can only roll back."""


class _Again(Exception):
    """The read under the locks found a package or a folder the first read missed."""


def _hold(queryset, no_key=False):
    """Lock the rows in id order; call inside ``transaction.atomic()``. Returns the ids of those still there."""
    return list(queryset.select_for_update(no_key=no_key).order_by("pk").values_list("pk", flat=True))


def _pinning(documents):
    """Ids of the packages that pin any of ``documents``, a queryset."""
    return set(PackageEvidence._base_manager.filter(document__in=documents)
               .values_list("package_control__package_id", flat=True))


def _hold_packages(ids):
    """Hold these packages: ``{id: status}`` for those still there. NO KEY still waits for a seal and holds one off."""
    if not ids:
        return {}
    return dict(EvidencePackage._base_manager.select_for_update(no_key=True).filter(pk__in=ids)
                .order_by("pk").values_list("pk", "status"))


def _referrers():
    """The relations the cascade writes when a document goes, in the order they are locked: rows that point at other rows
    locked here first (see the module's note), then by label, so the order never varies. Pins are left out: whatever
    writes a pin holds its package first, and the delete already holds every package it found pinning."""
    found = [rel for rel in get_candidate_relations_to_delete(Document._meta)
             if rel.related_model is not PackageEvidence and rel.field.remote_field.on_delete is not DO_NOTHING]
    place = _pointing_first({rel.related_model for rel in found})
    return sorted(found, key=lambda rel: (place[rel.related_model], rel.related_model._meta.label, rel.field.name))


def _pointing_first(models):
    """``{model: place}`` with every model that has a foreign key to another of ``models`` placed before it, and by label
    where nothing decides; models that point at one another keep their label order."""
    points_at = {model: {field.related_model for field in model._meta.concrete_fields
                         if field.is_relation and field.related_model in models and field.related_model is not model}
                 for model in models}
    order, left = [], sorted(models, key=lambda model: model._meta.label)
    while left:
        free = [model for model in left if not any(model in points_at[other] for other in left)]
        chosen = free[0] if free else left[0]
        order.append(chosen)
        left.remove(chosen)
    return {model: place for place, model in enumerate(order)}


def _hold_referrers(documents):
    """Hold the rows that point at ``documents``, a queryset, before the documents themselves (see the module's note)."""
    for rel in _referrers():
        _hold(rel.related_model._base_manager.filter(**{f"{rel.field.name}__in": documents}))


def _settle(documents, held):
    """With everything held: go on only if every package that pins ``documents`` is held and still a draft."""
    pinning = _pinning(documents)
    if not pinning <= held.keys():
        raise _Again
    if any(held[pk] != EvidencePackage.Status.DRAFT for pk in pinning):
        raise EvidenceHeld


def _committable():
    """Refuse to finish when something the cascade ran caught a database error: the transaction would then roll back at
    the end of the block, with no error, and the delete would be reported as done."""
    if transaction.get_connection().needs_rollback:
        raise Interrupted


def _subtree(folder_ids):
    """Ids of these folders and every folder below them, as the cascade finds them."""
    found = set(folder_ids)
    frontier = list(found)
    while frontier:
        frontier = [pk for pk in Folder._base_manager.filter(parent_id__in=frontier).values_list("pk", flat=True)
                    if pk not in found]
        found.update(frontier)
    return found


def _delete_documents(rows):
    """Delete the documents ``rows`` (a queryset) that are still there, all or none. Returns their ids."""
    for _ in range(ATTEMPTS):
        planned = _pinning(rows)
        try:
            with transaction.atomic():
                held = _hold_packages(planned)
                _hold_referrers(rows)
                present = _hold(rows)
                _settle(rows, held)
                for document in rows.order_by("pk"):
                    document.delete()
                _committable()
            return present
        except _Again:
            continue
    raise KeptChanging


def _delete_folders(ids):
    """Delete the folders among ``ids`` that are still there, with everything below them, all or none. Returns their
    ids."""
    roots = sorted(set(ids))
    for _ in range(ATTEMPTS):
        planned_folders = _subtree(roots)
        planned = _pinning(Document._base_manager.filter(folder_id__in=planned_folders))
        try:
            with transaction.atomic():
                held = _hold_packages(planned)
                folders = set(_hold(Folder._base_manager.filter(pk__in=planned_folders)))
                present = [pk for pk in roots if pk in folders]
                if not present:
                    return []
                # A folder moved in before these locks brought documents the first read did not see.
                subtree = _subtree(present)
                if not subtree <= folders:
                    raise _Again
                documents = Document._base_manager.filter(folder_id__in=subtree)
                _hold_referrers(documents)
                _hold(documents)
                _settle(documents, held)
                for pk in present:
                    # A folder below another one being deleted has already gone with it.
                    folder = Folder._base_manager.filter(pk=pk).first()
                    if folder is not None:
                        folder.delete()
                _committable()
            return present
        except _Again:
            continue
    raise KeptChanging


def delete_document(document):
    """Delete ``document`` unless a sealed or withdrawn package pins it (:class:`EvidenceHeld`). Raises ``Http404`` when
    it was deleted meanwhile, :class:`KeptChanging` when its pins kept changing under it, and :class:`Interrupted` when
    the cascade caught a database error, which leaves nothing that can be committed."""
    if not _delete_documents(Document._base_manager.filter(pk=document.pk)):
        raise Http404


def delete_folder(folder):
    """Delete ``folder`` and everything below it unless that takes a document out of a sealed or withdrawn package
    (:class:`EvidenceHeld`). Raises as :func:`delete_document` does."""
    if not _delete_folders([folder.pk]):
        raise Http404


def delete_documents(queryset):
    """:func:`delete_document` for every document in ``queryset`` (the Django admin's bulk delete): all or none."""
    return _delete_documents(Document._base_manager.filter(pk__in=queryset.values("pk")))


def delete_folders(queryset):
    """:func:`delete_folder` for every folder in ``queryset`` (the Django admin's bulk delete): all or none."""
    return _delete_folders(queryset.values_list("pk", flat=True))


def sealed_evidence(documents, packages=None):
    """The documents in ``documents``, a queryset, that a sealed or withdrawn package pins (one of ``packages``, when
    given): what no delete may take. A closed package never reopens, so a read of this needs no lock to refuse early."""
    closed = EvidencePackage._base_manager.filter(
        status__in=(EvidencePackage.Status.SEALED, EvidencePackage.Status.WITHDRAWN))
    if packages is not None:
        closed = closed.filter(pk__in=packages.values("pk"))
    return documents.filter(package_pins__package_control__package__in=closed).distinct()


def documents_below(folder_ids):
    """The documents in these folders and every folder below them, as the cascade of their delete finds them."""
    return Document._base_manager.filter(folder_id__in=_subtree(folder_ids))


def hold_folders(ids, no_key=True):
    """Hold the folders a move writes, before the row it moves; call inside ``transaction.atomic()``. Returns the ids
    still there, so a folder a delete took while the move waited reads as gone."""
    return set(_hold(Folder.objects.filter(pk__in=ids), no_key=no_key))


def hold_documents(ids):
    """Hold the documents a move writes, after its folders. Returns the ids still there."""
    return set(_hold(Document.objects.filter(pk__in=ids), no_key=True))
