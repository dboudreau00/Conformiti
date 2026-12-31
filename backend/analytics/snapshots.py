import logging

from django.db import DatabaseError, transaction
from django.db.models import Count
from django.utils import timezone

from compliance.models import Control, ControlEvidence
from documents.models import Document
from governance.models import Risk

from .models import ReadinessSnapshot

logger = logging.getLogger(__name__)
TREND_MONTHS = 6


def _measure(scored=None):
    from compliance.scoring import programme_score

    by_status = {row["status"]: row["n"] for row in Control.objects.values("status").annotate(n=Count("id"))}
    total = sum(by_status.values())
    not_applicable = by_status.get("not_applicable", 0)
    today = timezone.localdate()
    return {
        "total_controls": total,
        "applicable": total - not_applicable,
        "implemented": by_status.get("implemented", 0),
        "in_progress": by_status.get("in_progress", 0),
        "with_evidence": Control.objects.annotate(n=Count("evidence_links")).filter(n__gt=0).count(),
        "evidence_links": ControlEvidence.objects.count(),
        "documents_overdue": Document.objects.filter(next_review_date__lt=today).count(),
        "risks_open": Risk.objects.filter(status__in=[Risk.Status.OPEN, Risk.Status.MITIGATING]).count(),
        "score": (scored if scored is not None else programme_score())["score"],
    }


def record_today(force=False, scored=None):
    """Create (or, with ``force``, refresh) today's snapshot; returns None on a DatabaseError rather than raising.
    ``scored`` is a ``programme_score()`` result the caller already holds, so the program is not scored twice."""
    today = timezone.localdate()
    try:
        with transaction.atomic():
            snap = ReadinessSnapshot.objects.filter(date=today).first()
            created = snap is None
            if created:
                # get_or_create still decides a race for the day's row.
                snap, created = ReadinessSnapshot.objects.get_or_create(
                    date=today, defaults=_measure(scored))
            if not created and force:
                for k, v in _measure(scored).items():
                    setattr(snap, k, v)
                snap.save()
            return snap
    except DatabaseError:
        logger.exception("Could not record readiness snapshot")
        return None


def _month(day):
    return f"{day.year:04d}-{day.month:02d}"


def _measured(point, key):
    """Whether a point measured ``key``. A day with no applicable controls stores a share of 0 (``pct`` divides by
    nothing), which is no measurement: compared with it, 3 of 10 implemented would read as a 30-point rise."""
    if key == "pct":
        return bool(point["applicable"])
    return point[key] is not None


def _change(points, key):
    """The latest point's ``key`` less the last earlier point that measured it, with both months, or None when the
    latest point did not measure it or nothing earlier did. The two months need not be neighbours (a month without a
    snapshot, or a score recorded before scores were stored, is skipped), so the months travel with the delta and the
    screen names them instead of calling every pair "this month"."""
    measured = [p for p in points if _measured(p, key)]
    if len(measured) < 2 or measured[-1] is not points[-1]:
        return None
    before, latest = measured[-2], measured[-1]
    return {"pts": latest[key] - before[key], "from": before["month"], "to": latest["month"]}


def trend(months=TREND_MONTHS):
    """The last snapshot of each of the last ``months`` calendar months, plus two deltas between the latest point and
    the last earlier one that measured the same thing: ``delta_pts`` for the share implemented, ``score_delta_pts``
    for the readiness score. Each carries the two months it compares (``*_from``, ``*_to``, as ``YYYY-MM``) and
    ``current_month`` says which month it is now, so only last month to this month is called a monthly change.
    Months without a snapshot are omitted, never filled in, so no history is invented."""
    today = timezone.localdate()
    first_month = today.replace(day=1)
    for _ in range(months - 1):
        first_month = (first_month - timezone.timedelta(days=1)).replace(day=1)
    points = []
    seen = {}
    for snap in ReadinessSnapshot.objects.filter(date__gte=first_month).order_by("date"):
        seen[(snap.date.year, snap.date.month)] = snap  # last one per month wins
    for _key, snap in sorted(seen.items()):
        points.append({
            "label": snap.date.strftime("%b"),
            "month": _month(snap.date),
            "date": snap.date.isoformat(),
            "pct": snap.pct,
            "score": snap.score,
            "implemented": snap.implemented,
            "applicable": snap.applicable,
        })
    out = {"points": points, "current_month": _month(today)}
    for prefix, key in (("delta", "pct"), ("score_delta", "score")):
        change = _change(points, key) or {}
        out[f"{prefix}_pts"] = change.get("pts")
        out[f"{prefix}_from"] = change.get("from")
        out[f"{prefix}_to"] = change.get("to")
    return out
