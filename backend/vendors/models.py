"""Assurance is ``VendorAssessment`` rows; the register's risk view is derived from them, never typed in."""
from datetime import timedelta

from dateutil.relativedelta import relativedelta
from django.conf import settings
from django.db import models
from django.utils import timezone

from accounts.tenancy import TenantModel

# Answers are stored on the assessment as JSON keyed by ``id``. Short on purpose: a long sheet goes unfinished.
DEFAULT_QUESTIONNAIRE = [
    {"id": "soc2", "text": "Does the vendor hold a current SOC 2 Type II report (or equivalent)?", "area": "assurance"},
    {"id": "iso", "text": "Is the vendor certified to ISO/IEC 27001, and is the certificate current?",
     "area": "assurance"},
    {"id": "pentest", "text": "Has an independent penetration test been performed in the last 12 months?",
     "area": "assurance"},
    {"id": "data_location", "text": "Where is our data stored and processed, and can it leave that region?",
     "area": "data"},
    {"id": "encryption", "text": "Is our data encrypted in transit and at rest, and who holds the keys?",
     "area": "data"},
    {"id": "subprocessors", "text": "Which sub-processors handle our data, and are we told when that list changes?",
     "area": "data"},
    {"id": "access", "text": "Is access to our data limited by role, reviewed periodically, and protected by MFA?",
     "area": "access"},
    {"id": "incident", "text": "What is the incident notification commitment, in hours, and how is it delivered?",
     "area": "resilience"},
    {"id": "bcp", "text": "Is there a tested business-continuity plan, and what are the recovery objectives?",
     "area": "resilience"},
    {"id": "dpa", "text": "Is a data-processing agreement in place, and does it cover breach notification?",
     "area": "contract"},
    {"id": "exit", "text": "On termination, how and when is our data returned and deleted?", "area": "contract"},
    {"id": "insurance", "text": "Does the vendor carry cyber-liability insurance, and to what limit?",
     "area": "contract"},
]


class Vendor(TenantModel):
    class Tier(models.TextChoices):
        CRITICAL = "critical", "Critical"
        HIGH = "high", "High"
        MEDIUM = "medium", "Medium"
        LOW = "low", "Low"

    class Status(models.TextChoices):
        PROSPECTIVE = "prospective", "Prospective"
        ACTIVE = "active", "Active"
        OFFBOARDING = "offboarding", "Offboarding"
        OFFBOARDED = "offboarded", "Offboarded"

    class Cadence(models.TextChoices):
        QUARTERLY = "quarterly", "Quarterly"
        SEMIANNUAL = "semiannual", "Every 6 months"
        ANNUAL = "annual", "Annual"
        BIENNIAL = "biennial", "Every 2 years"

    CADENCE_DAYS = {"quarterly": 91, "semiannual": 182}
    # Calendar years, so an annual review lands on the anniversary across 29 February.
    CADENCE_YEARS = {"annual": 1, "biennial": 2}
    # Every word assurance() can give as the posture. "awaiting_review": nothing reviewed on file, only answers the
    # vendor returned that nobody here has reviewed. An add-on reads this tuple to know the core applies that rule.
    POSTURES = ("none", "awaiting_review", "unsatisfactory", "expired", "partial", "current")

    name = models.CharField(max_length=160)
    # The last matrix file's column layout, so the matrix can go back in their own shape:
    # {"columns": [{"name", "role"}], "file", "framework", "saved_at"}.
    matrix_layout = models.JSONField(null=True, blank=True)
    category = models.CharField(
        max_length=80, blank=True,
        help_text="What they do for us: cloud hosting, payroll, identity, security testing…",
    )
    website = models.URLField(blank=True)
    contact_name = models.CharField(max_length=160, blank=True)
    contact_email = models.EmailField(blank=True)
    tier = models.CharField(max_length=10, choices=Tier.choices, default=Tier.MEDIUM,
                            help_text="How much we depend on them and how bad a failure would be.")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    # Free text on purpose: classification schemes differ between organisations.
    data_handled = models.CharField(
        max_length=255, blank=True,
        help_text="What of ours they touch, e.g. 'customer PII, cardholder data'.",
    )
    services = models.TextField(blank=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="owned_vendors",
        help_text="The relationship owner accountable for this vendor.",
    )
    review_cadence = models.CharField(max_length=12, choices=Cadence.choices, default=Cadence.ANNUAL)
    last_reviewed = models.DateField(null=True, blank=True)
    next_review_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="created_vendors",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["workspace", "name"], name="uniq_vendor_name_per_workspace"),
        ]

    def __str__(self):
        return self.name

    def compute_next_review(self):
        """Counts from the last review or onboarding, never from now, or an edited vendor would never become overdue."""
        base = self.last_reviewed or (
            timezone.localtime(self.created_at).date() if self.created_at else timezone.localdate())
        if self.review_cadence in self.CADENCE_YEARS:
            self.next_review_date = base + relativedelta(years=self.CADENCE_YEARS[self.review_cadence])
        else:
            self.next_review_date = base + timedelta(days=self.CADENCE_DAYS[self.review_cadence])
        return self.next_review_date

    @property
    def is_live(self):
        return self.status in (self.Status.ACTIVE, self.Status.OFFBOARDING)

    def assurance(self, today=None):
        """Counts of current, expired and unsatisfactory assessments plus one posture word. The register, the score,
        the export and the notification feed all use it, so they never disagree. ``today`` lets a report read the
        posture as it stood on another day."""
        today = today or timezone.localdate()
        rows = list(self.assessments.all())
        current, expired, missing_result, unread = [], [], [], []
        for a in rows:
            if a.awaits_review:
                # The vendor's own answers, which nobody here has reviewed yet: awaiting review, neither assurance
                # nor lapsed, whatever date the row carries. Counted as current, they let a vendor improve its own
                # posture and rating by answering; counted as expired, as assurance held once and lapsed.
                unread.append(a)
            elif a.expires_at and a.expires_at < today:
                expired.append(a)
            elif a.result == VendorAssessment.Result.UNSATISFACTORY:
                missing_result.append(a)
            else:
                current.append(a)
        if not rows:
            posture = "none"
        elif missing_result:
            posture = "unsatisfactory"
        elif expired and not current:
            posture = "expired"
        elif expired:
            posture = "partial"
        elif current:
            posture = "current"
        else:
            posture = "awaiting_review"
        return {
            "posture": posture,
            "current": len(current),
            "expired": len(expired),
            "unsatisfactory": len(missing_result),
            "unread": len(unread),
            "review_overdue": bool(self.next_review_date and self.next_review_date < today),
        }

    def risk_rating(self, today=None):
        posture = self.assurance(today)["posture"]
        tier_rank = {"critical": 3, "high": 2, "medium": 1, "low": 0}[self.tier]
        # Answers awaiting review rank as nothing reviewed: a vendor's own word does not lower its rating.
        posture_rank = {"none": 3, "awaiting_review": 3, "unsatisfactory": 3, "expired": 2, "partial": 1,
                        "current": 0}[posture]
        score = tier_rank + posture_rank
        if score >= 5:
            return "critical"
        if score >= 3:
            return "high"
        if score >= 2:
            return "moderate"
        return "low"


class VendorAssessment(TenantModel):
    tenant_parent = "vendor"

    class Kind(models.TextChoices):
        SOC2_TYPE1 = "soc2_type1", "SOC 2 Type I"
        SOC2_TYPE2 = "soc2_type2", "SOC 2 Type II"
        ISO27001 = "iso27001", "ISO/IEC 27001 certificate"
        PCI_AOC = "pci_aoc", "PCI DSS AOC"
        PENTEST = "pentest", "Penetration test"
        QUESTIONNAIRE = "questionnaire", "Security questionnaire"
        DPA = "dpa", "Data-processing agreement"
        CONTRACT = "contract", "Contract / MSA"
        RESP_MATRIX = "resp_matrix", "Vendor's responsibility matrix"
        BRIDGE_LETTER = "bridge_letter", "Bridge letter"
        OTHER = "other", "Other"

    # The kinds a bridge letter bridges: a SOC report whose period ended while the next is still being written.
    BRIDGEABLE = ("soc2_type1", "soc2_type2")

    class Result(models.TextChoices):
        SATISFACTORY = "satisfactory", "Satisfactory"
        EXCEPTIONS = "exceptions", "Exceptions noted"
        UNSATISFACTORY = "unsatisfactory", "Unsatisfactory"
        PENDING = "pending", "Pending review"

    vendor = models.ForeignKey(Vendor, on_delete=models.CASCADE, related_name="assessments")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    title = models.CharField(max_length=200, blank=True)
    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)
    issued_at = models.DateField(null=True, blank=True)
    expires_at = models.DateField(null=True, blank=True,
                                  help_text="When this stops being acceptable evidence.")
    result = models.CharField(max_length=16, choices=Result.choices, default=Result.PENDING)
    document = models.ForeignKey(
        "documents.Document", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="vendor_assessments",
    )
    # Questionnaire answers keyed by question id: {"soc2": {"answer": "yes", "note": "..."}}.
    answers = models.JSONField(default=dict, blank=True)
    findings = models.TextField(blank=True, help_text="Exceptions, CUECs, anything to follow up.")
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="vendor_assessments_reviewed",
    )
    # When the bridge-letter reminder went out: one email per lapse, never one per day.
    bridge_reminded_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-issued_at", "-created_at"]

    def __str__(self):
        return f"{self.vendor} · {self.get_kind_display()}"

    @property
    def is_expired(self):
        return bool(self.expires_at and self.expires_at < timezone.localdate())

    @property
    def awaits_review(self):
        """A questionnaire the vendor returned that nobody here has reviewed: not assurance, and so never lapsed."""
        return self.kind == self.Kind.QUESTIONNAIRE and self.result == self.Result.PENDING


class SharedResponsibility(TenantModel):
    tenant_parent = "vendor"

    class Responsibility(models.TextChoices):
        PROVIDER = "provider", "Provider"
        CUSTOMER = "customer", "Customer"
        SHARED = "shared", "Shared"
        NOT_APPLICABLE = "not_applicable", "Not applicable"

    vendor = models.ForeignKey(Vendor, on_delete=models.CASCADE, related_name="shared_responsibilities")
    control = models.ForeignKey(
        "compliance.Control", on_delete=models.CASCADE, related_name="shared_responsibilities")
    responsibility = models.CharField(max_length=16, choices=Responsibility.choices)
    provider_statement = models.TextField(
        blank=True, help_text="What the provider does for this control.")
    customer_statement = models.TextField(
        blank=True, help_text="What remains ours to do (CUECs, configuration, monitoring).")
    source = models.CharField(
        max_length=16, default="manual",
        help_text="manual | import -- how this row came to exist.")
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="shared_responsibilities_edited",
    )
    updated_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["control"]
        unique_together = ("vendor", "control")
        verbose_name_plural = "shared responsibilities"

    def __str__(self):
        return f"{self.vendor}: {self.control.control_id} = {self.responsibility}"


class QuestionnaireInvite(TenantModel):
    """A time-boxed link to the questionnaire for someone with no account. Only the token's hash is stored."""
    tenant_parent = "vendor"
    DEFAULT_DAYS = 14
    MAX_DAYS = 90

    vendor = models.ForeignKey(Vendor, on_delete=models.CASCADE, related_name="questionnaire_invites")
    token_hash = models.CharField(max_length=64, unique=True)
    sent_to = models.EmailField()
    message = models.TextField(blank=True, help_text="A note to the vendor, included in the email.")
    sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="questionnaire_invites_sent",
    )
    sent_by_name = models.CharField(max_length=200, blank=True)
    sent_at = models.DateTimeField(auto_now_add=True)
    email_sent = models.BooleanField(default=False)
    expires_at = models.DateTimeField()
    opened_at = models.DateTimeField(null=True, blank=True)
    saved_at = models.DateTimeField(null=True, blank=True)
    draft = models.JSONField(default=dict, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    respondent_name = models.CharField(max_length=160, blank=True)
    respondent_title = models.CharField(max_length=160, blank=True)
    assessment = models.ForeignKey(
        VendorAssessment, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="invites",
    )
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="questionnaire_invites_revoked",
    )

    class Meta:
        ordering = ["-sent_at"]

    def __str__(self):
        return f"Questionnaire for {self.vendor} -> {self.sent_to}"

    @property
    def status(self):
        if self.submitted_at:
            return "submitted"
        if self.revoked_at:
            return "revoked"
        if self.expires_at <= timezone.now():
            return "expired"
        return "open"

    @property
    def is_live(self):
        return self.status == "open"
