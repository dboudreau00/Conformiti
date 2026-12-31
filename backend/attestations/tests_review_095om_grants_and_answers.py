"""Phase B review (B-K2) of the 0.9.5om round: checks decided again under the lock the competing write takes, so a write
that committed after the first check is seen. One connection never waits for itself, so each test commits the
competing write in the gap between the request's first check and its lock, as tests_review_095om_deletion_order.py
does.

- Issuing a package: a withdrawal (which revokes every grant under the package's lock) leaves no live grant behind.
- Revoking a grant: a revocation that landed meanwhile keeps who revoked it, and is not logged twice.
- Attaching to an auditor request: an accept that landed meanwhile is not given a new attachment, and two attaches of
  one document end in one row and a 400, not a database error.
- An auditor's conclusion or sample result does not land on a package withdrawn meanwhile."""
from contextlib import contextmanager
from unittest import mock

from django.utils import timezone

from audit.models import AuditLog
from documents.models import VIEW
from testutils import grant, make_doc, make_user

from . import access, pbc_views
from .models import (
    EvidencePackage, PackageControl, PackageEvidence, PackageGrant, PackageSample, PbcItem, PbcRequest,
)
from .tests import ASSERTION, PackageTestBase
from .views import PackageGrantViewSet


@contextmanager
def after_first_call(target, name, then):
    """Run ``then()`` once, just after the first call of ``target.name`` returns."""
    original = getattr(target, name)
    done = []

    def wrapper(*args, **kwargs):
        result = original(*args, **kwargs)
        if not done:
            done.append(True)
            then()
        return result

    with mock.patch.object(target, name, wrapper):
        yield


def withdraw_meanwhile(package, by):
    """What a withdrawal commits: the package withdrawn and every live grant on it revoked."""
    now = timezone.now()
    EvidencePackage.objects.filter(pk=package.pk).update(status=EvidencePackage.Status.WITHDRAWN, withdrawn_at=now)
    PackageGrant.objects.filter(package=package, revoked_at__isnull=True).update(revoked_at=now, revoked_by=by)


class SealedBase(PackageTestBase):
    def setUp(self):
        super().setUp()
        self.add_control()
        self.seal()
        self.assertEqual(self.issue_to(self.auditor).status_code, 201)
        self.auditor_client = self.client_for(self.auditor)


class IssueTests(SealedBase):
    def test_no_live_grant_lands_on_a_package_withdrawn_meanwhile(self):
        second = make_user("arlo", self.roles["Auditor"])
        original = PackageGrantViewSet._issue_or_renew
        done = []

        def withdrawn_first(*args):
            if not done:
                done.append(True)
                withdraw_meanwhile(self.package, self.manager)
            return original(*args)

        with mock.patch.object(PackageGrantViewSet, "_issue_or_renew", staticmethod(withdrawn_first)):
            r = self.issue_to(second)
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn("withdrawn", str(r.data["detail"]))
        self.assertFalse(PackageGrant.objects.filter(package=self.package, user=second).exists())
        self.assertFalse(PackageGrant.objects.filter(package=self.package, revoked_at__isnull=True).exists())

    def test_issuing_a_sealed_package_is_as_before(self):
        second = make_user("arlo", self.roles["Auditor"])
        self.assertEqual(self.issue_to(second).status_code, 201)
        self.assertTrue(PackageGrant.objects.get(package=self.package, user=second).is_live)


class RevokeTests(SealedBase):
    def test_a_revocation_that_landed_meanwhile_keeps_who_made_it(self):
        row = PackageGrant.objects.get(package=self.package, user=self.auditor)
        original = PackageGrantViewSet.get_object
        done = []

        def revoked_after_read(view_self):
            instance = original(view_self)
            if not done:
                done.append(True)
                PackageGrant.objects.filter(pk=row.pk).update(revoked_at=timezone.now(), revoked_by=self.manager)
            return instance

        before = AuditLog.objects.filter(action="delete", detail__startswith="revoked").count()
        with mock.patch.object(PackageGrantViewSet, "get_object", revoked_after_read):
            r = self.client_for(self.admin).delete(f"/api/package-grants/{row.pk}/")
        self.assertEqual(r.status_code, 400, getattr(r, "data", None))
        self.assertEqual(str(r.data["detail"]), "This access was already revoked.")
        self.assertEqual(PackageGrant.objects.get(pk=row.pk).revoked_by_id, self.manager.pk)
        self.assertEqual(AuditLog.objects.filter(action="delete", detail__startswith="revoked").count(), before)

    def test_a_revoke_is_as_before(self):
        row = PackageGrant.objects.get(package=self.package, user=self.auditor)
        self.assertEqual(self.manager_client.delete(f"/api/package-grants/{row.pk}/").status_code, 204)
        row.refresh_from_db()
        self.assertEqual(row.revoked_by_id, self.manager.pk)
        self.assertIsNotNone(row.revoked_at)
        self.assertEqual(self.manager_client.delete(f"/api/package-grants/{row.pk}/").status_code, 400)


class AttachTests(SealedBase):
    def setUp(self):
        super().setUp()
        line = self.manager_client.post("/api/pbc-requests/", {
            "package": self.package.pk, "title": "Termination tickets", "assignee": self.owner.pk}, format="json")
        self.assertEqual(line.status_code, 201, line.data)
        self.line = PbcRequest.objects.get(pk=line.data["id"])
        grant(self.tree.ctrl1, user=self.owner, level=VIEW)
        self.second = make_doc(self.tree.ctrl1, owner=self.owner, name="Ticket export", content=b"tickets")
        self.owner_client = self.client_for(self.owner)

    def attach(self, doc):
        return self.owner_client.post("/api/pbc-items/", {"request": self.line.pk, "document": doc.pk}, format="json")

    def test_an_accept_that_landed_meanwhile_gets_no_new_attachment(self):
        self.assertEqual(self.attach(self.doc).status_code, 201)
        r = self.owner_client.post(f"/api/pbc-requests/{self.line.pk}/provide/", {"response_note": "x"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)

        def accepted():
            PbcRequest.objects.filter(pk=self.line.pk).update(status=PbcRequest.Status.ACCEPTED)

        with after_first_call(pbc_views, "digest_and_size", accepted):
            r = self.attach(self.second)
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(str(r.data["detail"]), "This request is accepted.")
        self.assertEqual(list(PbcItem.objects.filter(request=self.line).values_list("document_id", flat=True)),
                         [self.doc.pk])

    def test_two_attaches_of_one_document_end_in_one_row(self):
        def attached_meanwhile():
            PbcItem.objects.create(request=self.line, document=self.second, document_name=self.second.name)

        with after_first_call(pbc_views, "digest_and_size", attached_meanwhile):
            r = self.attach(self.second)
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(str(r.data["document"]), "Already attached to this request.")
        self.assertEqual(PbcItem.objects.filter(request=self.line, document=self.second).count(), 1)

    def test_an_attach_is_as_before(self):
        r = self.attach(self.second)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["version"], self.second.version)


class AuditorWritesAfterWithdrawalTests(SealedBase):
    def setUp(self):
        super().setUp()
        self.row = PackageControl.objects.get(package=self.package)

    def test_a_conclusion_does_not_land_on_a_package_withdrawn_meanwhile(self):
        with after_first_call(access, "live_grant", lambda: withdraw_meanwhile(self.package, self.manager)):
            r = self.auditor_client.patch(f"/api/package-controls/{self.row.pk}/",
                                          {"design_conclusion": "no_exceptions"}, format="json")
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(PackageControl.objects.get(pk=self.row.pk).design_conclusion, "pending")

    def test_a_sample_result_does_not_land_on_a_package_withdrawn_meanwhile(self):
        sample = PackageSample.objects.create(package_control=self.row, identifier="TKT-1", sealed_in=True)
        with after_first_call(access, "live_grant", lambda: withdraw_meanwhile(self.package, self.manager)):
            r = self.auditor_client.patch(f"/api/package-samples/{sample.pk}/", {"result": "pass"}, format="json")
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(PackageSample.objects.get(pk=sample.pk).result, "pending")

    def test_a_sample_added_after_sealing_does_not_land_on_a_package_withdrawn_meanwhile(self):
        with after_first_call(access, "live_grant", lambda: withdraw_meanwhile(self.package, self.manager)):
            r = self.auditor_client.post("/api/package-samples/", {
                "package_control": self.row.pk, "identifier": "TKT-9"}, format="json")
        self.assertEqual(r.status_code, 400, r.data)
        self.assertFalse(PackageSample.objects.filter(identifier="TKT-9").exists())

    def test_an_auditors_own_selection_is_not_changed_or_removed_after_a_withdrawal_meanwhile(self):
        mine = PackageSample.objects.create(package_control=self.row, identifier="TKT-5", selected_by=self.auditor)
        with after_first_call(access, "live_grant", lambda: withdraw_meanwhile(self.package, self.manager)):
            r = self.auditor_client.patch(f"/api/package-samples/{mine.pk}/", {"description": "Moved"}, format="json")
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(PackageSample.objects.get(pk=mine.pk).description, "")
        EvidencePackage.objects.filter(pk=self.package.pk).update(status=EvidencePackage.Status.SEALED)
        PackageGrant.objects.filter(package=self.package).update(revoked_at=None, revoked_by=None)
        with after_first_call(access, "live_grant", lambda: withdraw_meanwhile(self.package, self.manager)):
            r = self.auditor_client.delete(f"/api/package-samples/{mine.pk}/")
        self.assertEqual(r.status_code, 400, getattr(r, "data", None))
        self.assertTrue(PackageSample.objects.filter(pk=mine.pk).exists())

    def test_the_auditor_still_concludes_and_tests_on_a_sealed_package(self):
        r = self.auditor_client.patch(f"/api/package-controls/{self.row.pk}/",
                                      {"design_conclusion": "no_exceptions"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        sample = PackageSample.objects.create(package_control=self.row, identifier="TKT-1", sealed_in=True)
        r = self.auditor_client.patch(f"/api/package-samples/{sample.pk}/", {"result": "pass"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(PackageSample.objects.get(pk=sample.pk).tested_by_id, self.auditor.pk)
        mine = PackageSample.objects.create(package_control=self.row, identifier="TKT-6", selected_by=self.auditor)
        r = self.auditor_client.patch(f"/api/package-samples/{mine.pk}/", {"description": "Row 6"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.auditor_client.delete(f"/api/package-samples/{mine.pk}/").status_code, 204)


class PinNoteTests(PackageTestBase):
    def test_a_pin_sent_without_a_note_has_none_not_the_word_none(self):
        self.add_control()
        row = PackageControl.objects.get(package=self.package)
        PackageEvidence.objects.filter(package_control=row).delete()
        other = make_doc(self.tree.ctrl1, owner=self.owner, name="Signed copy", content=b"signed")
        for document, body, stored in ((self.doc, {}, ""), (other, {"evidence_note": "Signed copy"}, "Signed copy")):
            r = self.manager_client.post("/api/package-evidence/", {
                "package_control": row.pk, "document": document.pk, **body}, format="json")
            self.assertEqual(r.status_code, 201, r.data)
            self.assertEqual(PackageEvidence.objects.get(package_control=row, document=document).evidence_note,
                             stored)


class RequestListAfterWithdrawalTests(SealedBase):
    """Phase B fix round (B-K2): a request raised just as the package is withdrawn is decided on the package as it
    stands under the hold a withdrawal waits for. tests_review_095om_grant_locks.py runs the other request-list writes
    against a withdrawal on two connections."""

    def test_a_request_raised_after_a_withdrawal_meanwhile_is_refused(self):
        for client in (self.auditor_client, self.manager_client):
            with self.subTest(side="auditor" if client is self.auditor_client else "organisation"):
                EvidencePackage.objects.filter(pk=self.package.pk).update(status=EvidencePackage.Status.SEALED)
                PackageGrant.objects.filter(package=self.package).update(revoked_at=None, revoked_by=None)
                with after_first_call(pbc_views, "_side", lambda: withdraw_meanwhile(self.package, self.manager)):
                    r = client.post("/api/pbc-requests/", {"package": self.package.pk, "title": "Leaver tickets"},
                                    format="json")
                self.assertEqual(r.status_code, 400, r.data)
                self.assertIn("withdrawn", str(r.data["detail"]))
                self.assertFalse(PbcRequest.objects.filter(title="Leaver tickets").exists())

    def test_requests_are_raised_as_before(self):
        r = self.auditor_client.post("/api/pbc-requests/", {"package": self.package.pk, "title": "Leaver tickets"},
                                     format="json")
        self.assertEqual(r.status_code, 201, r.data)
        r = self.manager_client.post("/api/pbc-requests/", {"package": self.package.pk, "title": "Joiner tickets"},
                                     format="json")
        self.assertEqual((r.status_code, r.data["reference"]), (201, "PBC-02"))


class DiffReadabilityTests(SealedBase):
    """Phase B round 2 (B-K2): the comparison with a predecessor the caller cannot read is refused before it is built."""

    def test_an_unreadable_predecessor_is_refused_without_building_the_comparison(self):
        rolled = self.manager_client.post(f"/api/evidence-packages/{self.package.pk}/roll_forward/", {}, format="json")
        self.assertEqual(rolled.status_code, 201, rolled.data)
        successor = EvidencePackage.objects.get(pk=rolled.data["id"])
        r = self.manager_client.post(f"/api/evidence-packages/{successor.pk}/seal/", {"assertion": ASSERTION},
                                     format="json")
        self.assertEqual(r.status_code, 200, r.data)
        other = make_user("arlo", self.roles["Auditor"])
        r = self.manager_client.post("/api/package-grants/", {
            "package": successor.pk, "user": other.pk,
            "expires_at": (timezone.now() + timezone.timedelta(days=30)).isoformat()}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        from . import rollforward

        with mock.patch.object(rollforward, "diff", wraps=rollforward.diff) as built:
            r = self.client_for(other).get(f"/api/evidence-packages/{successor.pk}/diff/")
            self.assertEqual(r.status_code, 403, r.data)
            built.assert_not_called()
            r = self.manager_client.get(f"/api/evidence-packages/{successor.pk}/diff/")
            self.assertEqual(r.status_code, 200, r.data)
            self.assertEqual(built.call_count, 1)
        r = self.manager_client.get(f"/api/evidence-packages/{self.package.pk}/diff/")
        self.assertEqual(r.status_code, 400, r.data)
