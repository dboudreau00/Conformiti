"""Per-user notifications computed on request, not stored. Each item's ``key`` must stay stable: read and dismissed
state (NotificationReceipt) is stored against it."""
from .wording import count_of

SEVERITY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
MAX_ITEMS = 40


def _in_days(n):
    return "today" if n == 0 else f"in {count_of(n, 'day')}"


def _days_ago(n):
    return "today" if n == 0 else f"{count_of(n, 'day')} ago"


def _n(key, category, severity, title, detail, to, as_of=None, occurrence=None):
    """``occurrence`` names this round of a notice that comes round again (the due date it is about, the outage it
    reports): read and dismissed state is kept per occurrence, so a notice dismissed once returns the next time."""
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
    """The notice as the API gives it."""
    return {k: v for k, v in item.items() if k != "occurrence"}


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
        posture = v.assurance()["posture"]
        if posture in ("expired", "none") and v.tier in ("critical", "high"):
            items.append(_n(
                f"vendor-assurance:{v.id}", "vendor", "high",
                f"No current assurance over {v.name}",
                f"{v.get_tier_display()} vendor with {'expired' if posture == 'expired' else 'no'} "
                "assessment on file", "/vendors",
            ))
    can_prompt = user.is_superuser or user.can_manage_frameworks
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
                "Record which controls they cover, or import their matrix.",
                f"/vendors?vendor={v.id}&tab=matrix", timezone.localtime(v.created_at).date(),
            ))
        elif total_controls and stated < total_controls * 0.5 and v.tier in ("critical", "high"):
            items.append(_n(
                f"vendor-matrix-partial:{v.id}", "vendor", "low",
                f"Responsibility matrix incomplete: {v.name}",
                f"{stated} of {total_controls} controls stated.",
                f"/vendors?vendor={v.id}&tab=matrix",
            ))

    soon = today + timezone.timedelta(days=60)
    for a in VendorAssessment.objects.filter(
        vendor__owner=user, expires_at__gte=today, expires_at__lte=soon
    ).select_related("vendor"):
        days = (a.expires_at - today).days
        items.append(_n(
            f"vendor-expiry:{a.id}", "vendor", "medium",
            f"{a.get_kind_display()} expires for {a.vendor.name}",
            f"Expires {a.expires_at.isoformat()} ({_in_days(days)})",
            f"/vendors?vendor={a.vendor_id}&tab=assessments", a.expires_at,
        ))
    for vendor, report in bridge_letter_gaps(user):
        items.append(_n(
            f"vendor-bridge:{vendor.id}", "vendor",
            "high" if vendor.tier in ("critical", "high") else "medium",
            f"Bridge letter needed from {vendor.name}",
            f"{report.get_kind_display()} lapsed on {report.expires_at.isoformat()} and nothing "
            "newer is on file. Ask for a bridge letter and file it against the vendor.",
            f"/vendors?vendor={vendor.id}&tab=assessments", report.expires_at,
            occurrence=f"{report.id}:{report.expires_at.isoformat()}",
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
            f"{timezone.localtime(inv.submitted_at).date().isoformat()}. Review the answers and record the outcome.",
            f"/vendors?vendor={inv.vendor_id}&tab=questionnaire", timezone.localtime(inv.submitted_at).date(),
        ))
    for inv in lapsed:
        items.append(_n(
            f"vendor-questionnaire-lapsed:{inv.id}", "vendor", "low",
            f"Questionnaire unanswered by {inv.vendor.name}",
            f"The link sent to {inv.sent_to} expired on {timezone.localtime(inv.expires_at).date().isoformat()} "
            f"{'after being opened' if inv.opened_at else 'without being opened'}. Send it again or chase them.",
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
            items.append(_n(
                f"risk-high:{r.id}", "risk", "medium",
                f"{r.rating.title()} risk assigned to you: {r.title}",
                f"Score {r.score}" + (f" · due {r.due_date.isoformat()}" if r.due_date else ""),
                "/risks", r.due_date,
            ))
    return items


def _event_items(user, today):
    from calendar_app.models import CalendarEvent

    items = []
    my_events = CalendarEvent.objects.filter(assignee=user, completed=False)
    for e in my_events:
        days = (e.date - today).days
        if days < 0:
            items.append(_n(
                f"event-overdue:{e.id}", "event", "high",
                f"Event overdue: {e.title}",
                f"Was due {e.date.isoformat()}", "/", e.date,
            ))
        elif days <= 7:
            items.append(_n(
                f"event-soon:{e.id}", "event", "low",
                f"Event coming up: {e.title}",
                f"{e.date.isoformat()} ({_in_days(days)})", "/", e.date,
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
                occurrence=flagged["latest"].isoformat(timespec="minutes") if flagged["latest"] else None,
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
                "Remediation past its target date", "/risks", today, occurrence=late["latest"],
            ))
        no_eu = Control.objects.annotate(n=Count("evidence_links")).filter(n=0).count()
        if no_eu:
            items.append(_n(
                "digest-evidence-gap", "evidence", "low",
                f"{count_of(no_eu, 'control')} {'has' if no_eu == 1 else 'have'} no evidence linked",
                "Attach documents to close coverage gaps", "/controls", today,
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
                "Owned by other team members", "/documents", today, occurrence=late["latest"],
            ))
    return items


def _pbc_items(user, today):
    from django.utils import timezone

    from attestations import access as package_access
    from attestations.models import EvidencePackage, PbcRequest
    from django.db.models import Count, Max

    items = []
    # Through the readable set, as the request list itself is: an auditor named on a line stops hearing about it when
    # their grant is revoked or runs out.
    mine = package_access.readable_pbc_requests(user).filter(
        assignee=user, status__in=PbcRequest.ACTIONABLE,
    ).exclude(package__status=EvidencePackage.Status.WITHDRAWN).select_related("package")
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
        late = PbcRequest.objects.filter(
            status__in=PbcRequest.ACTIONABLE, due_date__lt=today,
        ).exclude(package__status=EvidencePackage.Status.WITHDRAWN).exclude(assignee=user).aggregate(
            n=Count("id"), latest=Max("due_date"))
        org_overdue = late["n"]
        if org_overdue:
            items.append(_n(
                "digest-pbc-overdue", "pbc", "high",
                f"{count_of(org_overdue, 'auditor request')} overdue",
                "Assigned to other people, past their due date", "/packages", today, occurrence=late["latest"],
            ))
        unassigned = PbcRequest.objects.filter(
            status__in=PbcRequest.ACTIONABLE, assignee__isnull=True,
        ).exclude(package__status=EvidencePackage.Status.WITHDRAWN).count()
        if unassigned:
            items.append(_n(
                "digest-pbc-unassigned", "pbc", "medium",
                f"{count_of(unassigned, 'auditor request')} without an owner",
                "Assign each one so it gets chased", "/packages", today,
            ))
    if getattr(user, "is_auditor", False):
        for pkg in package_access.readable_packages(user):
            waiting = pkg.pbc_requests.filter(status=PbcRequest.Status.PROVIDED).count()
            if waiting:
                items.append(_n(
                    f"pbc-awaiting:{pkg.id}", "pbc", "medium",
                    f"{count_of(waiting, 'answer')} to review in {pkg.name}",
                    "Provided by the organisation; accept or return each one", "/packages", today,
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


def build(user):
    from django.utils import timezone

    today = timezone.localdate()
    items = []
    for section in (
        _document_items, _vendor_items, _risk_items, _event_items, _meeting_items, _scanner_items,
        _register_digest_items, _document_backlog_items, _pbc_items, _access_review_items,
    ):
        items += section(user, today)
    items.sort(key=lambda i: (SEVERITY_RANK.get(i["severity"], 9), i["as_of"] or ""))
    return items[:MAX_ITEMS]
