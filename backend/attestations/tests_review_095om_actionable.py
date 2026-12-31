"""Review 2026-12-27, R5: an auditor request on a withdrawn package is history, not work. The rule in
``attestations.actionable`` is the one every count and queue uses; withdrawal keeps each line's status and keeps the
package readable."""
import datetime

from django.db.models import Count
from django.utils import timezone

from . import access
from .actionable import actionable, actionable_q, is_actionable
from .models import EvidencePackage, PbcRequest
from .tests import PackageTestBase

STATUSES = [choice for choice, _label in PbcRequest.Status.choices]


class TheRuleTests(PackageTestBase):
    """Every request status on a draft, a sealed and a withdrawn package."""

    def setUp(self):
        super().setUp()
        self.expected = set()
        for package_status in (EvidencePackage.Status.DRAFT, EvidencePackage.Status.SEALED,
                               EvidencePackage.Status.WITHDRAWN):
            package = EvidencePackage.objects.create(name=f"Rule {package_status}", status=package_status)
            for ordinal, status in enumerate(STATUSES, start=1):
                request = PbcRequest.objects.create(package=package, ordinal=ordinal, reference=f"R-{ordinal}",
                                                    title=f"{package_status} {status}", status=status)
                if status in ("open", "returned") and package_status != EvidencePackage.Status.WITHDRAWN:
                    self.expected.add(request.pk)

    def test_open_and_returned_lines_count_unless_their_package_is_withdrawn(self):
        self.assertEqual(len(self.expected), 4)
        self.assertEqual(set(actionable().values_list("pk", flat=True)), self.expected)

    def test_the_row_rule_and_the_aggregate_agree_with_the_query(self):
        for request in PbcRequest.objects.select_related("package"):
            with self.subTest(request=request.title):
                self.assertEqual(is_actionable(request), request.pk in self.expected)
        counted = PbcRequest.objects.aggregate(n=Count("id", filter=actionable_q()))["n"]
        self.assertEqual(counted, len(self.expected))

    def test_a_chained_readable_set_stays_as_narrow_as_it_was(self):
        self.assertEqual(actionable(access.readable_pbc_requests(self.auditor)).count(), 0)
        self.assertEqual(set(actionable(access.readable_pbc_requests(self.manager)).values_list("pk", flat=True)),
                         self.expected)


class WithdrawalTests(PackageTestBase):
    """Through the real withdraw endpoint: open, overdue, high-priority and returned work all fall to zero, and the
    package and its lines read exactly as they did."""

    def setUp(self):
        super().setUp()
        self.add_control()
        self.seal()
        past = timezone.localdate() - datetime.timedelta(days=5)
        self.lines = [
            PbcRequest.objects.create(package=self.package, ordinal=1, reference="PBC-01", title="Access list",
                                      status="open", priority="high", due_date=past),
            PbcRequest.objects.create(package=self.package, ordinal=2, reference="PBC-02", title="Change tickets",
                                      status="returned", returned_note="Needs the approver"),
            PbcRequest.objects.create(package=self.package, ordinal=3, reference="PBC-03", title="Board minute",
                                      status="accepted"),
        ]

    def withdraw(self):
        r = self.manager_client.post(f"/api/evidence-packages/{self.package.pk}/withdraw/",
                                     {"reason": "Engagement ended"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)

    def test_before_withdrawal_both_lines_are_work(self):
        self.assertEqual(actionable().count(), 2)

    def test_after_withdrawal_nothing_on_the_package_is_work(self):
        self.withdraw()
        mine = actionable().filter(package=self.package)
        self.assertEqual(mine.count(), 0)
        self.assertEqual(mine.filter(due_date__lt=timezone.localdate()).count(), 0)
        self.assertEqual(mine.filter(priority="high").count(), 0)

    def test_withdrawal_keeps_each_lines_status_and_the_package_stays_readable(self):
        self.withdraw()
        self.assertEqual([PbcRequest.objects.get(pk=line.pk).status for line in self.lines],
                         ["open", "returned", "accepted"])
        package = self.manager_client.get(f"/api/evidence-packages/{self.package.pk}/")
        self.assertEqual(package.status_code, 200, package.data)
        self.assertEqual(package.data["status"], "withdrawn")
        listed = self.manager_client.get(f"/api/pbc-requests/?package={self.package.pk}")
        self.assertEqual(listed.status_code, 200, listed.data)
        rows = listed.data["results"] if isinstance(listed.data, dict) else listed.data
        self.assertEqual(sorted((row["reference"], row["status"]) for row in rows),
                         [("PBC-01", "open"), ("PBC-02", "returned"), ("PBC-03", "accepted")])
