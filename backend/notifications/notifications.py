"""Per-user notifications computed on request, not stored. Each item's ``key`` names its subject and must stay stable;
with the occurrence added (``receipt_key``) it is what read and dismissed state (NotificationReceipt) is stored against,
and the ``id`` the API gives the browser."""
import re
from datetime import date, datetime

from .wording import count_of

SEVERITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
MAX_ITEMS = 40
# Every id is made here, from keys and dates: printable ASCII with no spaces, cut to the receipt column's 120.
ID_SHAPE = re.compile(r"[\x21-\x7e]{1,120}")
# Digests whose occurrence is their newest member (an id or a date) rise as they grow and fall as they shrink. A
# dismissal or a read mark holds while the digest only shrinks, and ends when a member newer than the marked one joins.
# Their occurrence also names the workspace (_in_workspace): receipts are per person, and one person can read several
# workspaces, whose digests share a key.
_RISING = {
    "digest-evidence-gap": int, "digest-pbc-unassigned": int,
    "digest-risks-overdue": date.fromisoformat, "digest-docs-overdue": date.fromisoformat,
    "digest-pbc-overdue": date.fromisoformat, "digest-quarantined": datetime.fromisoformat,
}


def is_id(value):
    """Whether ``value`` has the shape of a notification id. Anything else cannot be in a feed, and is refused before
    it reaches a query: some databases answer a NUL or a lone surrogate with an error rather than a miss."""
    return isinstance(value, str) and ID_SHAPE.fullmatch(value) is not None


def _marker(key, occurrence):
    """``(scope, value)`` to compare the occurrence of a notice that rises as it grows (see _RISING) by, or None for a
    notice that does not. Raises ValueError for an occurrence of another shape, such as one stored by an older release.
    Answers waiting in a package need no scope: the package id is unique across workspaces."""
    if key.startswith("pbc-awaiting:"):
        return "", datetime.fromisoformat(occurrence)
    read = _RISING.get(key)
    if read is None:
        return None
    scope, sep, value = occurrence.partition(":")
    if not sep or not scope.startswith("w"):
        raise ValueError(occurrence)
    return scope, read(value)


def _in_workspace(value):
    """A digest's occurrence: its newest member, in the active workspace (``w<id>:<member>``)."""
    if value is None:
        return None
    from accounts import tenancy

    return f"w{tenancy.current_id() or 0}:{value.isoformat() if hasattr(value, 'isoformat') else value}"


def _in_days(n):
    return "today" if n == 0 else f"in {count_of(n, 'day')}"


def _days_ago(n):
    return "today" if n == 0 else f"{count_of(n, 'day')} ago"


def _n(key, category, severity, title, detail, to, as_of=None, occurrence=None):
    """``occurrence`` names this round of a notice that comes round again (the due date it is about, the outage it
    reports): read and dismissed state is kept per occurrence, so a notice dismissed once returns the next time.
    Every notice whose date or subject can move gives one; a notice back on an occurrence already dismissed stays
    dismissed. Those without are about something that happens once (a returned, filed or lapsed questionnaire, an
    access review, which cannot reopen) or a state with nothing to date it (half a vendor matrix): their dismissal
    lasts while the key is in the feed. Digests name their newest member and hold a dismissal while they shrink
    (_RISING), so a member that joins with an older date or id than the newest does not bring them back."""
    return {
        "key": key,
        "category": category,
        "severity": severity,
        "title": title,
        "detail": detail,
        "to": to,
        "as_of": as_of.isoformat() if as_of else None,
        "occurrence": str(occurrence) if occurrence not in (None, "") else None,
    }


def receipt_key(item):
    """The key a person's read or dismissed state for ``item`` is stored under: the notice's own key, and its
    occurrence when it has one."""
    occurrence = item.get("occurrence")
    return f"{item['key']}@{occurrence}"[:120] if occurrence else item["key"]


def public(item):
    """The notice as the API gives it. ``id`` names this occurrence: the browser sends it back to dismiss or mark read,
    so a screen drawn before the notice moved on (a new due date, another outage) cannot act on the newer one."""
    return {"id": receipt_key(item), **{k: v for k, v in item.items() if k != "occurrence"}}


# Each source imports its models inside its function, so this module loads without Django configured and takes no part
# in app-load ordering.
def _document_items(user, today):
    from documents.models import Document

    items = []
    my_docs = (
        Document.objects.filter(owner=user)
        .exclude(next_review_date__isnull=True)
        .select_related("folder")
    )
    for d in my_docs:
        days = (d.next_review_date - today).days
        if days < 0:
            items.append(_n(
                f"doc-overdue:{d.id}", "doc_review", "high",
                f"Review overdue: {d.name}",
                f"Was due {d.next_review_date.isoformat()} ({_days_ago(-days)})",
                "/documents", d.next_review_date, occurrence=d.next_review_date,
            ))
        elif days <= 14:
            items.append(_n(
                f"doc-due:{d.id}", "doc_review", "medium",
                f"Review due soon: {d.name}",
                f"Due {d.next_review_date.isoformat()} ({_in_days(days)})",
                "/documents", d.next_review_date, occurrence=d.next_review_date,
            ))
    return items


def _vendor_items(user, today):
    from compliance.models import Control
    from django.db.models import Count
    from django.utils import timezone
    from vendors.assurance import bridge_letter_gaps
    from vendors.models import QuestionnaireInvite, SharedResponsibility, Vendor, VendorAssessment

    items = []
    my_vendors = Vendor.objects.filter(
        owner=user, status__in=("active", "offboarding")).prefetch_related("assessments")
    for v in my_vendors:
        if v.next_review_date and v.next_review_date < today:
            items.append(_n(
                f"vendor-review:{v.id}", "vendor", "high",
                f"Vendor review overdue: {v.name}",
                f"Was due {v.next_review_date.isoformat()}", "/vendors", v.next_review_date,
                occurrence=v.next_review_date,
            ))
        assurance = v.assurance()
        posture = assurance["posture"]
        # Answers nobody has reviewed are not assurance (Vendor.assurance): with nothing else on file the vendor has
        # none, and the alert says what is waiting. The review itself is asked for by the medium questionnaire notice.
        if posture in ("expired", "none", "awaiting_review") and v.tier in ("critical", "high"):
            # Nothing ever on file is one occurrence and each latest lapse another, so a dismissal holds until a
            # report filed since then lapses in its turn; answers awaiting review never lapse, so they move nothing.
            # Read from the prefetched rows: no query a vendor.
            lapsed = [a.expires_at for a in v.assessments.all() if a.is_expired and not a.awaits_review]
            held = {"expired": "expired", "awaiting_review": "no reviewed"}.get(posture, "no")
            detail = f"{v.get_tier_display()} vendor with {held} assessment on file"
            if assurance["unread"]:
                detail += ". Questionnaire answers on file are waiting for review."
            items.append(_n(
                f"vendor-assurance:{v.id}", "vendor", "high",
                f"No current assurance over {v.name}", detail, "/vendors",
                occurrence=max(lapsed).isoformat() if lapsed else "none",
            ))
    can_prompt = user.is_superuser or user.can_manage_frameworks
    # What these notices ask for (a matrix, an outcome) is written by framework managers only: a vendor's owner without
    # that is told who records it, not sent to a form that refuses them.
    record = ("Review the answers and record the outcome" if can_prompt
              else "Review the answers; a framework manager records the outcome")
    prompt_vendors = Vendor.objects.filter(status__in=("prospective", "active"))
    if not can_prompt:
        prompt_vendors = prompt_vendors.filter(owner=user)
    total_controls = Control.objects.exclude(status="not_applicable").count()
    # One grouped count, not one a vendor: the bell asks for this feed every minute from every open tab.
    stated_by = dict(SharedResponsibility.objects.filter(vendor__in=prompt_vendors)
                     .values_list("vendor").annotate(n=Count("id")))
    for v in prompt_vendors.select_related("owner"):
        stated = stated_by.get(v.id, 0)
        if stated == 0:
            age = (today - timezone.localtime(v.created_at).date()).days
            severity = "high" if v.tier in ("critical", "high") else "medium"
            items.append(_n(
                f"vendor-onboard:{v.id}", "vendor", severity,
                f"New vendor: state responsibilities for {v.name}",
                f"No shared responsibility matrix yet ({count_of(age, 'day')} since onboarding). "
                + ("Record which controls they cover, or import their matrix." if can_prompt
                   else "A framework manager records which controls they cover, or imports their matrix."),
                f"/vendors?vendor={v.id}&tab=matrix", timezone.localtime(v.created_at).date(),
                # A tier raised to critical or high makes it a high notice, which a dismissal of the medium one does
                # not hide.
                occurrence="high" if severity == "high" else None,
            ))
        elif total_controls and stated < total_controls * 0.5 and v.tier in ("critical", "high"):
            items.append(_n(
                f"vendor-matrix-partial:{v.id}", "vendor", "low",
                f"Responsibility matrix incomplete: {v.name}",
                f"{stated} of {total_controls} controls stated.",
                f"/vendors?vendor={v.id}&tab=matrix",
            ))

    soon = today + timezone.timedelta(days=60)
    # Answers awaiting review are not assurance, so they are not assurance about to run out either.
    for a in VendorAssessment.objects.filter(
        vendor__owner=user, expires_at__gte=today, expires_at__lte=soon
    ).exclude(kind=VendorAssessment.Kind.QUESTIONNAIRE, result=VendorAssessment.Result.PENDING).select_related(
            "vendor"):
        days = (a.expires_at - today).days
        items.append(_n(
            f"vendor-expiry:{a.id}", "vendor", "medium",
            f"{a.get_kind_display()} expires for {a.vendor.name}",
            f"Expires {a.expires_at.isoformat()} ({_in_days(days)})",
            f"/vendors?vendor={a.vendor_id}&tab=assessments", a.expires_at, occurrence=a.expires_at,
        ))
    for vendor, report in bridge_letter_gaps(user):
        # A bridge letter filed for this gap that has lapsed too opens the gap again: a new occurrence. From the
        # prefetched rows.
        letters = [a.expires_at for a in vendor.assessments.all()
                   if a.kind == VendorAssessment.Kind.BRIDGE_LETTER and a.expires_at
                   and report.expires_at <= a.expires_at < today]
        items.append(_n(
            f"vendor-bridge:{vendor.id}", "vendor",
            "high" if vendor.tier in ("critical", "high") else "medium",
            f"Bridge letter needed from {vendor.name}",
            f"{report.get_kind_display()} lapsed on {report.expires_at.isoformat()} and nothing "
            "newer is on file. "
            + ("Ask for a bridge letter and file it against the vendor." if can_prompt
               else "Ask for a bridge letter; a framework manager files it against the vendor."),
            f"/vendors?vendor={vendor.id}&tab=assessments", report.expires_at,
            occurrence=f"{report.id}:{report.expires_at.isoformat()}"
            + (f":{max(letters).isoformat()}" if letters else ""),
        ))
    returned = QuestionnaireInvite.objects.filter(
        submitted_at__isnull=False, assessment__isnull=False,
        assessment__result=VendorAssessment.Result.PENDING,
    ).select_related("vendor", "assessment")
    lapsed = QuestionnaireInvite.objects.filter(
        submitted_at__isnull=True, revoked_at__isnull=True, expires_at__lt=timezone.now(),
        expires_at__gte=timezone.now() - timezone.timedelta(days=30),
    ).select_related("vendor")
    if not can_prompt:
        returned = returned.filter(vendor__owner=user)
        lapsed = lapsed.filter(vendor__owner=user)
    for inv in returned:
        answered = sum(1 for a in (inv.assessment.answers or {}).values() if a.get("answer"))
        items.append(_n(
            f"vendor-questionnaire:{inv.assessment_id}", "vendor", "medium",
            f"Questionnaire returned by {inv.vendor.name}",
            f"{inv.respondent_name or inv.sent_to} answered {count_of(answered, 'question')} on "
            f"{timezone.localtime(inv.submitted_at).date().isoformat()}. {record}.",
            f"/vendors?vendor={inv.vendor_id}&tab=assessments", timezone.localtime(inv.submitted_at).date(),
        ))
    # Answers filed here with no link behind them, and no result recorded: until someone reviews them they are not
    # assurance (Vendor.assurance), so they are asked about as returned answers are, for the same people, on the
    # vendors that are not offboarded.
    filed = VendorAssessment.objects.filter(
        kind=VendorAssessment.Kind.QUESTIONNAIRE, result=VendorAssessment.Result.PENDING, invites__isnull=True,
    ).exclude(vendor__status=Vendor.Status.OFFBOARDED).select_related("vendor")
    if not can_prompt:
        filed = filed.filter(vendor__owner=user)
    for a in filed:
        filed_on = timezone.localtime(a.created_at).date()
        items.append(_n(
            f"vendor-questionnaire-filed:{a.id}", "vendor", "medium",
            f"Questionnaire awaiting review: {a.vendor.name}",
            f"Filed on {filed_on.isoformat()} with no result recorded. {record}. "
            "Until then they do not count as assurance.",
            f"/vendors?vendor={a.vendor_id}&tab=assessments", filed_on,
        ))
    for inv in lapsed:
        items.append(_n(
            f"vendor-questionnaire-lapsed:{inv.id}", "vendor", "low",
            f"Questionnaire unanswered by {inv.vendor.name}",
            f"The link sent to {inv.sent_to} expired on {timezone.localtime(inv.expires_at).date().isoformat()} "
            f"{'after being opened' if inv.opened_at else 'without being opened'}. "
            + ("Send it again or chase them." if can_prompt
               else "Chase them, or ask a framework manager to send it again."),
            f"/vendors?vendor={inv.vendor_id}&tab=questionnaire", timezone.localtime(inv.expires_at).date(),
        ))
    return items


def _risk_items(user, today):
    from governance.models import Risk

    items = []
    my_risks = Risk.objects.filter(
        owner=user, status__in=[Risk.Status.OPEN, Risk.Status.MITIGATING]
    ).select_related("control")
    for r in my_risks:
        if r.due_date and r.due_date < today:
            items.append(_n(
                f"risk-overdue:{r.id}", "risk", "high",
                f"Risk remediation overdue: {r.title}",
                f"{r.rating.title()} ({r.score}) · due {r.due_date.isoformat()}",
                "/risks", r.due_date, occurrence=r.due_date,
            ))
        elif r.rating in ("critical", "high"):
            # The rating and the due date it names: a high risk raised to critical, or given a new date, is a new
            # notice, and a dismissal of the old one does not hide it.
            items.append(_n(
                f"risk-high:{r.id}", "risk", "medium",
                f"{r.rating.title()} risk assigned to you: {r.title}",
                f"Score {r.score}" + (f" · due {r.due_date.isoformat()}" if r.due_date else ""),
                "/risks", r.due_date,
                occurrence=f"{r.rating}:{r.due_date.isoformat()}" if r.due_date else r.rating,
            ))
    return items


def _event_items(user, today):
    from calendar_app.models import CalendarEvent

    items = []
    my_events = CalendarEvent.objects.filter(assignee=user, completed=False)
    for e in my_events:
        days = (e.date - today).days
        # Per date: an event moved to another day is a new occurrence.
        if days < 0:
            items.append(_n(
                f"event-overdue:{e.id}", "event", "high",
                f"Event overdue: {e.title}",
                f"Was due {e.date.isoformat()}", "/", e.date, occurrence=e.date,
            ))
        elif days <= 7:
            items.append(_n(
                f"event-soon:{e.id}", "event", "low",
                f"Event coming up: {e.title}",
                f"{e.date.isoformat()} ({_in_days(days)})", "/", e.date, occurrence=e.date,
            ))
    return items


def _meeting_items(user, today):
    from django.db.models import Count

    from governance.models import MeetingMinute, MeetingSeries

    items = []
    mine = list(MeetingSeries.objects.filter(owner=user, active=True))
    held_by = dict(MeetingMinute.objects.filter(series__in=mine, date__year=today.year)
                   .values_list("series").annotate(n=Count("id")))
    for series in mine:
        held = held_by.get(series.id, 0)
        expected = series.expected_to_date(today)
        if held < expected:
            items.append(_n(
                f"meeting-behind:{series.id}", "meeting", "medium",
                f"Meeting cadence behind: {series.name}",
                f"{held} of {series.required_per_year} held this year (expected {expected})",
                "/meetings", today, occurrence=f"{today.year}:{expected}",
            ))
    return items


def _scanner_items(user, today):
    items = []
    if getattr(user, "can_manage_users", False) or getattr(user, "can_manage_frameworks", False):
        from django.db.models import Count, Max

        from documents import monitor
        state = monitor.probe()
        if state["enabled"] and state["reachable"] is False:
            since = state["down_since"]
            items.append(_n(
                "scanner-down", "system", "critical",
                "Malware scanner unreachable: uploads are being refused",
                f"The malware scanner has not answered since "
                f"{since.isoformat(timespec='minutes') if since else 'the last check'}. "
                "Evidence cannot be filed until it is back.",
                "/documents", today, occurrence=since.isoformat(timespec="minutes") if since else None,
            ))
        flagged = monitor.quarantined().aggregate(n=Count("id"), latest=Max("quarantined_at"))
        held = flagged["n"]
        if held:
            items.append(_n(
                "digest-quarantined", "system", "high",
                f"{count_of(held, 'document')} in quarantine",
                "The scanner matched a signature on a stored file; it cannot be opened until "
                "a re-scan clears it or it is deleted.", "/documents", today,
                occurrence=_in_workspace(flagged["latest"].isoformat(timespec="minutes") if flagged["latest"] else None),
            ))
    return items


def _register_digest_items(user, today):
    from compliance.models import Control
    from django.db.models import Count, Max
    from governance.models import Risk

    items = []
    if getattr(user, "can_manage_frameworks", False):
        late = Risk.objects.filter(
            status__in=[Risk.Status.OPEN, Risk.Status.MITIGATING], due_date__lt=today
        ).aggregate(n=Count("id"), latest=Max("due_date"))
        overdue_risks = late["n"]
        if overdue_risks:
            items.append(_n(
                "digest-risks-overdue", "risk", "high",
                f"{count_of(overdue_risks, 'risk')} overdue across the register",
                "Remediation past its target date", "/risks", today, occurrence=_in_workspace(late["latest"]),
            ))
        # Controls carry no date, so the newest one in the gap names the occurrence, as the latest due date does for
        # the other digests: controls added since a dismissal bring the notice back.
        gap = Control.objects.annotate(links=Count("evidence_links")).filter(links=0).aggregate(
            n=Count("id"), newest=Max("id"))
        no_eu = gap["n"]
        if no_eu:
            items.append(_n(
                "digest-evidence-gap", "evidence", "low",
                f"{count_of(no_eu, 'control')} {'has' if no_eu == 1 else 'have'} no evidence linked",
                "Attach documents to close coverage gaps", "/controls", today, occurrence=_in_workspace(gap["newest"]),
            ))
    return items


def _document_backlog_items(user, today):
    from django.db.models import Count, Max

    from documents.models import Document

    items = []
    if getattr(user, "can_manage_documents", False) or getattr(user, "can_view_all", False):
        late = (Document.objects.filter(next_review_date__lt=today).exclude(owner=user)
                .aggregate(n=Count("id"), latest=Max("next_review_date")))
        org_overdue = late["n"]
        if org_overdue:
            items.append(_n(
                "digest-docs-overdue", "doc_review", "medium",
                f"{count_of(org_overdue, 'document')} past {'its' if org_overdue == 1 else 'their'} review date",
                "Owned by other team members", "/documents", today, occurrence=_in_workspace(late["latest"]),
            ))
    return items


def _pbc_items(user, today):
    from django.utils import timezone

    from attestations import access as package_access
    from attestations.actionable import actionable_q
    from attestations.models import PbcRequest
    from django.db.models import Count, Max, Q

    items = []
    # Through the readable set, as the request list itself is: an auditor named on a line stops hearing about it when
    # their grant is revoked or runs out. Work still owed only (attestations.actionable).
    mine = package_access.readable_pbc_requests(user).filter(
        actionable_q(), assignee=user).select_related("package")
    for r in mine:
        if r.status == PbcRequest.Status.RETURNED:
            items.append(_n(
                f"pbc-returned:{r.id}", "pbc", "high",
                f"Returned by the auditor: {r.reference} {r.title}",
                (r.returned_note or "Needs more")[:160] + f" · {r.package.name}",
                "/packages", timezone.localtime(r.returned_at).date() if r.returned_at else today,
                occurrence=r.returned_at.isoformat(timespec="seconds") if r.returned_at else None,
            ))
            continue
        if r.due_date and r.due_date < today:
            items.append(_n(
                f"pbc-overdue:{r.id}", "pbc", "high",
                f"Auditor request overdue: {r.reference} {r.title}",
                f"Was due {r.due_date.isoformat()} ({_days_ago((today - r.due_date).days)}) · {r.package.name}",
                "/packages", r.due_date, occurrence=r.due_date,
            ))
        elif r.due_date and (r.due_date - today).days <= 7:
            items.append(_n(
                f"pbc-due:{r.id}", "pbc", "medium",
                f"Auditor request due soon: {r.reference} {r.title}",
                f"Due {r.due_date.isoformat()} ({_in_days((r.due_date - today).days)}) · {r.package.name}",
                "/packages", r.due_date, occurrence=r.due_date,
            ))
    if getattr(user, "can_manage_frameworks", False):
        late = PbcRequest.objects.filter(actionable_q(), due_date__lt=today).exclude(assignee=user).aggregate(
            n=Count("id"), latest=Max("due_date"))
        org_overdue = late["n"]
        if org_overdue:
            items.append(_n(
                "digest-pbc-overdue", "pbc", "high",
                f"{count_of(org_overdue, 'auditor request')} overdue",
                "Assigned to other people, past their due date", "/packages", today, occurrence=_in_workspace(late["latest"]),
            ))
        # The newest request without an owner names the occurrence: requests raised since a dismissal bring it back.
        orphans = PbcRequest.objects.filter(actionable_q(), assignee__isnull=True).aggregate(
            n=Count("id"), newest=Max("id"))
        unassigned = orphans["n"]
        if unassigned:
            items.append(_n(
                "digest-pbc-unassigned", "pbc", "medium",
                f"{count_of(unassigned, 'auditor request')} without an owner",
                "Assign each one so it gets chased", "/packages", today, occurrence=_in_workspace(orphans["newest"]),
            ))
    if getattr(user, "is_auditor", False):
        for pkg in package_access.readable_packages(user):
            # The latest answer in the package, waiting or not, names the occurrence: an answer provided after a
            # dismissal brings the notice back, and accepting one of the waiting answers does not.
            figures = pkg.pbc_requests.aggregate(
                waiting=Count("id", filter=Q(status=PbcRequest.Status.PROVIDED)), latest=Max("provided_at"))
            waiting = figures["waiting"]
            if waiting:
                items.append(_n(
                    f"pbc-awaiting:{pkg.id}", "pbc", "medium",
                    f"{count_of(waiting, 'answer')} to review in {pkg.name}",
                    "Provided by the organisation; accept or return each one", "/packages", today,
                    occurrence=figures["latest"].isoformat(timespec="seconds") if figures["latest"] else None,
                ))
    return items


def _access_review_items(user, today):
    from governance.models import AccessReview, AccessReviewItem

    items = []
    is_admin = getattr(user, "can_manage_users", False)
    is_auditor = getattr(user, "is_auditor", False)
    if is_admin or is_auditor:
        for review in AccessReview.objects.filter(status=AccessReview.Status.OPEN):
            pending = review.items.filter(decision=AccessReviewItem.Decision.PENDING).count()
            if is_admin:
                items.append(_n(
                    f"access-review:{review.id}", "access_review", "medium",
                    f"Access review open: {review.name}",
                    f"{count_of(pending, 'decision')} pending",
                    "/user-audit", today,
                ))
            else:
                items.append(_n(
                    f"access-review-audit:{review.id}", "access_review", "info",
                    f"Access review in progress: {review.name}",
                    f"{count_of(pending, 'decision')} pending",
                    "/user-audit", today,
                ))
    return items


def notices(user):
    """Every notice for ``user``, most severe and then oldest first, before dismissals and the cut. The core's own:
    an add-on's notices join in ``build``."""
    from django.utils import timezone

    today = timezone.localdate()
    items = []
    for section in (
        _document_items, _vendor_items, _risk_items, _event_items, _meeting_items, _scanner_items,
        _register_digest_items, _document_backlog_items, _pbc_items, _access_review_items,
    ):
        items += section(user, today)
    items.sort(key=lambda i: (SEVERITY_RANK.get(i["severity"], 9), i["as_of"] or ""))
    return items


def build(user):
    """``user``'s feed: their notices less the occurrences they have dismissed, cut to MAX_ITEMS. Dismissals come off
    before the cut: otherwise forty dismissed notices fill the feed and hide the rest until their conditions change."""
    items = notices(user)
    dismissed = held(user, items, "dismissed_at")
    return [i for i in items if receipt_key(i) not in dismissed][:MAX_ITEMS]


def held(user, items, field):
    """The receipt keys among ``items`` that ``user`` has marked: ``field`` is ``dismissed_at`` or ``seen_at``. Asked in
    slices: past the limit a backlog can be long, and SQLite caps the parameters one query may carry. A rising digest
    (_RISING) also counts as marked while a mark on the same digest, in the same workspace, names a member as new as
    its newest, so it stays dismissed or read as the digest shrinks."""
    from django.db.models import Q

    from .models import NotificationReceipt

    marked = {f"{field}__isnull": False}
    keys = sorted({receipt_key(i) for i in items})
    found = set()
    for start in range(0, len(keys), 500):
        found.update(NotificationReceipt.objects.filter(
            user=user, key__in=keys[start:start + 500], **marked).values_list("key", flat=True))
    rising = {}
    for item in items:
        if not item.get("occurrence") or receipt_key(item) in found:
            continue
        try:
            current = _marker(item["key"], item["occurrence"])
        except ValueError:
            continue
        if current is not None:
            rising[item["key"]] = (receipt_key(item), current)
    if not rising:
        return found
    # By prefix, not one term a digest: an auditor can have answers waiting in a thousand packages, and SQLite
    # refuses an expression that deep.
    prefixes = {"pbc-awaiting:" if key.startswith("pbc-awaiting:") else "digest-" for key in rising}
    by_prefix = Q()
    for prefix in prefixes:
        by_prefix |= Q(key__startswith=prefix)
    for key in NotificationReceipt.objects.filter(by_prefix, user=user, **marked).values_list("key", flat=True):
        subject, _, occurrence = key.partition("@")
        if subject not in rising:
            continue
        current_key, (scope, newest) = rising[subject]
        try:
            stored = _marker(subject, occurrence)
            if stored[0] == scope and stored[1] >= newest:
                found.add(current_key)
        except (TypeError, ValueError):
            # A marker of another shape (an older release, another workspace's kind of value): it holds nothing.
            continue
    return found
