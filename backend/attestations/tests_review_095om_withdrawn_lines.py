"""Review 2026-12-27, R5, the core's own screens: once a package is withdrawn its request lines are history. They keep
their statuses and stay readable, but none reads as overdue, the package summary counts none as open or returned, and
the assignee's work list (``?mine=1``, the "Auditor requests assigned to you" panel) leaves them out."""
import datetime

from django.utils import timezone

from .models import EvidencePackage, PbcRequest
from .tests import PackageTestBase


class WithdrawnLinesTests(PackageTestBase):
    """A sealed package with an overdue open line and a returned line assigned to the control owner, and an accepted
    line; a second sealed package holds an overdue open line of theirs that stays work throughout."""

    def setUp(self):
        super().setUp()
        self.add_control()
        self.seal()
        past = timezone.localdate() - datetime.timedelta(days=4)
        self.overdue = PbcRequest.objects.create(
            package=self.package, ordinal=1, reference="PBC-01", title="Access list", status="open",
            priority="high", due_date=past, assignee=self.owner, assignee_name="Owen Tester")
        self.returned = PbcRequest.objects.create(
            package=self.package, ordinal=2, reference="PBC-02", title="Change tickets", status="returned",
            due_date=past, assignee=self.owner, assignee_name="Owen Tester")
        PbcRequest.objects.create(package=self.package, ordinal=3, reference="PBC-03", title="Board minute",
                                  status="accepted", due_date=past)
        self.other = EvidencePackage.objects.create(name="ISO 27001 surveillance", status="sealed")
        self.live = PbcRequest.objects.create(
            package=self.other, ordinal=1, reference="PBC-01", title="Risk register", status="open", due_date=past,
            assignee=self.owner, assignee_name="Owen Tester")
        self.owner_client = self.client_for(self.owner)

    def withdraw(self):
        r = self.manager_client.post(f"/api/evidence-packages/{self.package.pk}/withdraw/",
                                     {"reason": "Engagement ended"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)

    def mine(self):
        r = self.owner_client.get("/api/pbc-requests/?mine=1")
        self.assertEqual(r.status_code, 200, r.data)
        return sorted((row["package_name"], row["reference"], row["is_overdue"]) for row in r.data["results"])

    def summary(self):
        r = self.manager_client.get(f"/api/evidence-packages/{self.package.pk}/")
        self.assertEqual(r.status_code, 200, r.data)
        return r.data["pbc_summary"]

    def test_before_withdrawal_both_lines_are_the_assignees_work_and_count_as_open(self):
        self.assertEqual(self.mine(), [("ISO 27001 surveillance", "PBC-01", True), ("SOC 2 fieldwork", "PBC-01", True),
                                       ("SOC 2 fieldwork", "PBC-02", True)])
        self.assertEqual(self.summary(), {"total": 3, "open": 1, "provided": 0, "accepted": 1, "returned": 1,
                                          "withdrawn": 0, "overdue": 2, "closed": 0})

    def test_a_withdrawn_packages_lines_leave_the_assignees_work_list(self):
        self.withdraw()
        self.assertEqual(self.mine(), [("ISO 27001 surveillance", "PBC-01", True)])

    def test_the_summary_counts_them_closed_and_none_overdue(self):
        self.withdraw()
        summary = self.summary()
        self.assertEqual(summary, {"total": 3, "open": 0, "provided": 0, "accepted": 1, "returned": 0,
                                   "withdrawn": 0, "overdue": 0, "closed": 2})
        self.assertEqual(sum(v for k, v in summary.items() if k not in ("total", "overdue")), summary["total"])

    def test_no_line_of_a_withdrawn_package_is_overdue_and_each_keeps_its_status(self):
        self.withdraw()
        listed = self.manager_client.get(f"/api/pbc-requests/?package={self.package.pk}")
        self.assertEqual(listed.status_code, 200, listed.data)
        self.assertEqual(sorted((row["reference"], row["status"], row["is_overdue"]) for row in listed.data["results"]),
                         [("PBC-01", "open", False), ("PBC-02", "returned", False), ("PBC-03", "accepted", False)])
        self.assertFalse(PbcRequest.objects.select_related("package").get(pk=self.overdue.pk).is_overdue)
        self.assertTrue(PbcRequest.objects.select_related("package").get(pk=self.live.pk).is_overdue)

    def test_the_assignee_can_still_read_the_line_by_its_id_and_do_nothing_to_it(self):
        self.withdraw()
        r = self.owner_client.get(f"/api/pbc-requests/{self.overdue.pk}/")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((r.data["status"], r.data["package_status"], r.data["is_overdue"]),
                         ("open", "withdrawn", False))
        self.assertFalse(any(r.data["can"].values()))
