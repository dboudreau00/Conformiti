"""Phase B final gaps (B-K2): the auditor-request reminders read work still owed through the one rule
(attestations.actionable), the claim included: a line whose package is withdrawn after the scan read it is not
emailed."""
from unittest import mock

from django.test import override_settings
from django.utils import timezone

from attestations.models import EvidencePackage, PbcRequest
from testutils import APITestBase

from . import tasks


@override_settings(EMAIL_PROVIDER="console", COMPLIANCE_TEAM_EMAIL="grc@test.local", REVIEW_ALERT_LEAD_DAYS=[7])
class ReminderClaimTests(APITestBase):
    def setUp(self):
        super().setUp()
        due = timezone.localdate() + timezone.timedelta(days=3)
        self.lines = []
        for name in ("FY26 Type II", "FY26 ISO"):
            package = EvidencePackage.objects.create(name=name, status=EvidencePackage.Status.SEALED,
                                                     created_by=self.manager)
            self.lines.append(PbcRequest.objects.create(package=package, ordinal=1, reference="PBC-01",
                                                        title="Leaver tickets", due_date=due, assignee=self.owner))

    def test_a_line_withdrawn_with_its_package_after_the_read_is_not_claimed_or_sent(self):
        later = []

        def send_then_withdraw_the_other(req, *_args, **_kwargs):
            # While the first line's reminder goes out, the other line's package is withdrawn.
            other = next(line for line in self.lines if line.pk != req.pk)
            EvidencePackage.objects.filter(pk=other.package_id).update(status=EvidencePackage.Status.WITHDRAWN)
            later.append(other.pk)
            return True

        with mock.patch.object(tasks, "_notify_pbc", side_effect=send_then_withdraw_the_other) as sent:
            tasks.run_pbc_scan()
        self.assertEqual(sent.call_count, 1)
        self.assertEqual(PbcRequest.objects.get(pk=later[0]).reminders_sent, [])

    def test_both_are_sent_when_nothing_changes(self):
        with mock.patch.object(tasks, "_notify_pbc", return_value=True) as sent:
            self.assertEqual(tasks.run_pbc_scan(), 2)
        self.assertEqual(sent.call_count, 2)
