"""Which auditor requests are still somebody's work: one rule for every count, list and queue that asks.

A request is actionable while its status is open or returned (``PbcRequest.ACTIONABLE``) and its package has not been
withdrawn. Withdrawal closes the request list and keeps each line's status as it stood, as history, so the status alone
cannot tell that nobody owes an answer any more: a figure built on it alone kept counting work that had ended (review
2026-12-27, R5). The package and its lines stay readable to whoever could read them; only the counting changes.
"""
from django.db.models import Q


def live_package_q():
    """Requests whose package is not withdrawn, whatever their own status: the lines a work list may show. A ``Q``
    over ``PbcRequest`` that joins the package."""
    from .models import EvidencePackage

    return ~Q(package__status=EvidencePackage.Status.WITHDRAWN)


def actionable_q():
    """The rule as a ``Q`` over ``PbcRequest``, for ``filter()`` or an aggregate's ``filter=``. It joins the package."""
    from .models import PbcRequest

    return Q(status__in=PbcRequest.ACTIONABLE) & live_package_q()


def actionable(queryset=None):
    """``queryset`` of requests (by default every request in the active workspace) narrowed to the actionable ones.
    Chained, so a readable set stays as narrow as it was."""
    from .models import PbcRequest

    return (PbcRequest.objects.all() if queryset is None else queryset).filter(actionable_q())


def is_actionable(request):
    """The same rule for one request in hand. Reads its package."""
    from .models import EvidencePackage, PbcRequest

    return (request.status in PbcRequest.ACTIONABLE
            and request.package.status != EvidencePackage.Status.WITHDRAWN)
