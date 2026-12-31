"""The vendor's side is unauthenticated and keyed by the link token: read the questions and its own draft, save
validated answers, submit once. Nothing else in the product is reachable from the link."""
import hashlib
import logging
import secrets

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from accounts import tenancy
from audit.events import write_entry
from audit.middleware import _client_ip
from notifications.wording import count_of

from .models import DEFAULT_QUESTIONNAIRE, QuestionnaireInvite, Vendor, VendorAssessment

logger = logging.getLogger(__name__)

QUESTION_IDS = {q["id"] for q in DEFAULT_QUESTIONNAIRE}
QUESTION_TEXT = {q["id"]: q["text"] for q in DEFAULT_QUESTIONNAIRE}
ANSWER_VALUES = ("yes", "no", "partial", "n/a", None)


class QuestionnaireError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def validate_answers(value):
    """The one validation both sides use. Raises ValueError with a message the person filling the form can act on, so
    a question is named by its own text, never by its id."""
    if not isinstance(value, dict):
        raise ValueError("Your answers could not be read. Reload the page and try again.")
    unknown = set(value) - QUESTION_IDS
    if unknown:
        raise ValueError("Some of these questions are no longer on the questionnaire. Reload the page and try again.")
    for qid, entry in value.items():
        if not isinstance(entry, dict) or entry.get("answer") not in ANSWER_VALUES:
            raise ValueError(f"{QUESTION_TEXT[qid]} Choose Yes, No, Partial or N/A.")
        if len(str(entry.get("note", ""))) > 1000:
            raise ValueError(f"{QUESTION_TEXT[qid]} The note is too long (1000 characters at most).")
    return {
        qid: {"answer": entry.get("answer"), "note": str(entry.get("note") or "")[:1000]}
        for qid, entry in value.items()
    }


def _hash(token):
    return hashlib.sha256(str(token or "")[:256].encode("utf-8")).hexdigest()


class LinkBaseUnset(Exception):
    """PUBLIC_URL is not configured and nothing may stand in for it."""


def _trusted_origins():
    """Origins the operator has already named in configuration."""
    out = set()
    for key in ("CSRF_TRUSTED_ORIGINS", "CORS_ALLOWED_ORIGINS"):
        for entry in getattr(settings, key, None) or ():
            entry = (entry or "").strip().rstrip("/")
            if entry:
                out.add(entry)
    return out


def public_base(request):
    """``PUBLIC_URL`` decides where the link points: the token is a bearer credential, so the host must not come from
    the request (``Origin`` is attacker-chosen). Off DEBUG an unset URL is refused (REVIEWS.md (0.9.5 review), S-5)."""
    configured = getattr(settings, "PUBLIC_URL", "") or ""
    if configured:
        return configured.rstrip("/")
    if not getattr(settings, "DEBUG", False):
        raise LinkBaseUnset(
            "The address vendors reach this workspace at is not set, so a questionnaire link cannot be built. "
            "Ask an administrator to set it, then send the invitation again.")
    if request is None:
        return ""
    origin = (request.headers.get("Origin") or "").strip().rstrip("/")
    if origin and origin in _trusted_origins():
        return origin
    return request.build_absolute_uri("/").rstrip("/")


def public_link(request, token):
    return f"{public_base(request)}/questionnaire/{token}"


def find(token):
    """The invite behind a token, or None; live or not, so the public page can say a link expired or was used."""
    if not token or len(token) > 256:
        return None
    return QuestionnaireInvite.objects.select_related("vendor", "sent_by").filter(
        token_hash=_hash(token)).first()


def _audit(request, invite, action, detail):
    try:
        # In a savepoint of its own (write_entry): a failed insert caught here must not leave a surrounding transaction
        # unable to commit.
        write_entry(
            user=(request.user if request is not None and getattr(request, "user", None)
                  and request.user.is_authenticated else None),
            action=action, object_type="vendor-questionnaire", object_id=str(invite.pk),
            detail=str(detail)[:255], ip_address=_client_ip(request) if request is not None else None,
        )
    except Exception:
        logger.exception("Failed to record a questionnaire event")


def create_invite(vendor, request, email, days=None, message=""):
    """Issue a link and email it; returns ``(invite, link)``, the one time the link exists in the clear."""
    # Before anything is created: a link nobody can build safely must not revoke the vendor's live invitation.
    try:
        public_base(request)
    except LinkBaseUnset as exc:
        raise QuestionnaireError("public_url", str(exc))
    try:
        days = QuestionnaireInvite.DEFAULT_DAYS if days in (None, "") else int(days)
    except (TypeError, ValueError):
        raise QuestionnaireError("days", "Days must be a whole number.")
    if days < 1 or days > QuestionnaireInvite.MAX_DAYS:
        raise QuestionnaireError("days", f"Give the vendor between 1 and {QuestionnaireInvite.MAX_DAYS} days.")
    # Text only: a number or a list sent as the address has no strip(), and answered 500.
    email = email.strip() if isinstance(email, str) else ""
    if not email or "@" not in email:
        raise QuestionnaireError("email", "Say who at the vendor should receive the questionnaire.")
    token = secrets.token_urlsafe(32)
    user = request.user
    with transaction.atomic():
        # One live link per vendor: a second send supersedes the first. The vendor row is locked because
        # revoke-then-create has nothing else to lock: two simultaneous sends would leave two links live.
        Vendor.objects.select_for_update().filter(pk=vendor.pk).first()
        QuestionnaireInvite.objects.filter(
            vendor=vendor, submitted_at__isnull=True, revoked_at__isnull=True,
            expires_at__gt=timezone.now(),
        ).update(revoked_at=timezone.now(), revoked_by=user)
        invite = QuestionnaireInvite.objects.create(
            vendor=vendor, token_hash=_hash(token), sent_to=email[:254],
            message=str(message or "")[:2000], sent_by=user,
            sent_by_name=(user.get_full_name() or user.get_username())[:200],
            expires_at=timezone.now() + timezone.timedelta(days=days),
        )
    link = public_link(request, token)
    invite.email_sent = _send_invite(invite, link)
    invite.save(update_fields=["email_sent"])
    _audit(request, invite, "create",
           f"questionnaire sent to {email} for {vendor.name}, {count_of(days, 'day')}"
           f"{'' if invite.email_sent else ' (email not sent)'}")
    return invite, link


def _send_invite(invite, link):
    from notifications.email_service import send_templated_email

    org = tenancy.organisation_name()
    subject = f"Security questionnaire from {org or invite.sent_by_name} for {invite.vendor.name}"
    context = {
        "invite": invite, "vendor": invite.vendor, "link": link, "organisation": org,
        "sender": invite.sent_by_name, "deadline": timezone.localtime(invite.expires_at).date(),
        "questions": DEFAULT_QUESTIONNAIRE, "message": invite.message,
    }
    try:
        return bool(send_templated_email(subject, "questionnaire_invite", context, [invite.sent_to]))
    except Exception:
        logger.exception("Questionnaire email to %s failed", invite.sent_to)
        return False


def revoke(invite, request):
    """Withdraw the link, decided under the row lock ``submit`` takes: a submission that lands between a check made on
    an earlier read and this write would otherwise leave both timestamps and a withdrawal event for a filed answer."""
    with transaction.atomic():
        locked = QuestionnaireInvite.objects.select_for_update().get(pk=invite.pk)
        if locked.submitted_at:
            raise QuestionnaireError("state", "This questionnaire was already submitted.")
        withdrawn = locked.revoked_at is None
        if withdrawn:
            locked.revoked_at = timezone.now()
            locked.revoked_by = request.user
            locked.save(update_fields=["revoked_at", "revoked_by"])
    invite.refresh_from_db()
    if withdrawn:
        # Only the request that withdrew it records a withdrawal; a repeat answers the same and records nothing.
        _audit(request, invite, "delete", f"questionnaire link for {invite.vendor.name} revoked")
    return invite


def public_state(invite, request=None):
    """What the public page shows, never the vendor's other data. A link no longer open returns only its state:
    the draft, names, address and private message must not reach whoever holds a dead URL (L-6)."""
    if invite.status != "open":
        # The state alone, not even timestamps: they would tell a holder of a dead URL when the vendor filed (L-3).
        return {"status": invite.status, "questions": [], "answers": {}}
    if invite.opened_at is None:
        invite.opened_at = timezone.now()
        invite.save(update_fields=["opened_at"])
    org = tenancy.organisation_name()
    return {
        "status": invite.status,
        "vendor": invite.vendor.name,
        "organisation": org,
        "sender": invite.sent_by_name,
        "sent_to": invite.sent_to,
        "message": invite.message,
        "expires_at": invite.expires_at,
        "submitted_at": invite.submitted_at,
        "respondent_name": invite.respondent_name,
        "questions": DEFAULT_QUESTIONNAIRE,
        "answers": invite.draft if invite.status == "open" else {},
        "saved_at": invite.saved_at,
    }


DRAFT_AUDIT_EVERY = timezone.timedelta(hours=1)


def _require_live(invite):
    if invite is None:
        raise QuestionnaireError("unknown", "This questionnaire link is not valid.")
    if invite.status == "submitted":
        raise QuestionnaireError("submitted", "This questionnaire was already submitted. Thank you.")
    if invite.status == "revoked":
        raise QuestionnaireError("revoked", "This questionnaire link was withdrawn. Ask your contact for a new one.")
    if invite.status == "expired":
        raise QuestionnaireError("expired", "This questionnaire link has expired. Ask your contact for a new one.")


def save_draft(invite, answers, request=None):
    _require_live(invite)
    try:
        clean = validate_answers(answers)
    except ValueError as exc:
        raise QuestionnaireError("answers", str(exc))
    with transaction.atomic():
        # Re-read under the lock submit and revoke take: a save that passed the check above before the link closed
        # must not write its draft over the answers that were filed.
        locked = QuestionnaireInvite.objects.select_for_update().get(pk=invite.pk)
        _require_live(locked)
        previous = locked.saved_at
        locked.draft = clean
        locked.saved_at = timezone.now()
        locked.save(update_fields=["draft", "saved_at"])
    invite.draft, invite.saved_at = locked.draft, locked.saved_at
    # One entry an hour at most. The page saves as the vendor types, and whoever holds the link is not signed in: an
    # entry a save would let them fill a trail nobody can prune.
    if previous is None or locked.saved_at - previous >= DRAFT_AUDIT_EVERY:
        _audit(request, invite, "update", f"questionnaire draft for {invite.vendor.name} saved")
    return invite


def submit(invite, answers, respondent_name, respondent_title="", request=None):
    """Turn the answers into a pending assessment. Once."""
    _require_live(invite)
    name = str(respondent_name or "").strip()[:160]
    if not name:
        raise QuestionnaireError("name", "Give your name so we know who answered.")
    try:
        clean = validate_answers(answers)
    except ValueError as exc:
        raise QuestionnaireError("answers", str(exc))
    answered = sum(1 for a in clean.values() if a.get("answer"))
    if answered == 0:
        raise QuestionnaireError("answers", "Answer at least one question before submitting.")
    now = timezone.now()
    with transaction.atomic():
        # Re-read under a lock: two submits of the same link race to one row.
        locked = QuestionnaireInvite.objects.select_for_update().get(pk=invite.pk)
        _require_live(locked)
        assessment = VendorAssessment.objects.create(
            vendor=locked.vendor, kind=VendorAssessment.Kind.QUESTIONNAIRE,
            title=f"Questionnaire answered by {locked.vendor.name}"[:200],
            issued_at=timezone.localdate(), result=VendorAssessment.Result.PENDING,
            answers=clean,
            findings=(f"Answered by {name}"
                      f"{' (' + str(respondent_title).strip()[:160] + ')' if respondent_title else ''} "
                      f"<{locked.sent_to}> on {timezone.localdate().isoformat()} through the emailed "
                      f"questionnaire; {answered} of {len(DEFAULT_QUESTIONNAIRE)} answered. Pending review."),
        )
        locked.draft = clean
        locked.saved_at = now
        locked.submitted_at = now
        locked.respondent_name = name
        locked.respondent_title = str(respondent_title or "").strip()[:160]
        locked.assessment = assessment
        locked.save(update_fields=["draft", "saved_at", "submitted_at", "respondent_name",
                                   "respondent_title", "assessment"])
    invite.refresh_from_db()
    _audit(request, invite, "create",
           f"questionnaire for {invite.vendor.name} submitted by {name} <{invite.sent_to}>: "
           f"{answered} answered -> assessment {assessment.pk}")
    _notify_returned(invite, assessment, answered)
    from notifications import webhooks
    webhooks.post_event(
        "questionnaire.returned", f"Questionnaire returned by {invite.vendor.name}",
        f"{name} answered {answered} of {len(DEFAULT_QUESTIONNAIRE)} questions; filed as a pending "
        "assessment for review.",
        facts=[("Vendor tier", invite.vendor.get_tier_display()),
               ("Answered 'No'", sum(1 for a in clean.values() if a.get("answer") == "no"))],
        path=f"/vendors?vendor={invite.vendor_id}&tab=assessments", severity="medium")
    return assessment


def _notify_returned(invite, assessment, answered):
    from documents.serializers import person_name
    from notifications.email_service import send_templated_email
    from notifications.tasks import compliance_inbox

    vendor = invite.vendor
    recipients = []
    if vendor.owner and vendor.owner.email:
        recipients.append(vendor.owner.email)
    if invite.sent_by and invite.sent_by.email:
        recipients.append(invite.sent_by.email)
    recipients.append(compliance_inbox())
    context = {
        "vendor": vendor, "invite": invite, "assessment": assessment, "answered": answered,
        "total": len(DEFAULT_QUESTIONNAIRE),
        "owner_name": person_name(vendor.owner) or "team",
        # The outcome is recorded by framework managers only: an owner without that is told who records it.
        "owner_records": vendor.owner is None or vendor.owner.can_manage_frameworks,
        "noes": sum(1 for a in assessment.answers.values() if a.get("answer") == "no"),
    }
    try:
        send_templated_email(f"[Review] {vendor.name} returned their security questionnaire",
                             "questionnaire_returned", context, recipients)
    except Exception:
        logger.exception("Questionnaire-returned email for vendor %s failed", vendor.pk)
