"""Phase B review (B-K2) of the 0.9.5om round, on two PostgreSQL connections: an issue waits for a withdrawal that holds
the package and then reads it withdrawn; an attach waits for an accept that holds the request and then reads it
accepted. tests_review_095om_grants_and_answers.py runs the same overlaps on one connection."""
from unittest import skipUnless

from django.db import connection
from django.utils import timezone

from documents.models import Document
from testutils import make_doc, make_roles, make_user

from . import pbc_views
from . import views as package_views
from .models import PackageGrant, PbcItem, PbcRequest
from .tests import ASSERTION
from .tests_review_095om_deletion_locks import TwoConnectionBase, held_before


@skipUnless(connection.vendor == "postgresql", "two connections that wait for each other need PostgreSQL")
class IssueAgainstWithdrawalTests(TwoConnectionBase):
    def test_the_issue_waits_for_the_withdrawal_and_is_refused(self):
        sealed = self.as_manager().post(self.seal_url, {"assertion": ASSERTION}, format="json")
        self.assertEqual(sealed.status_code, 200, sealed.data)
        auditor = make_user("aria", make_roles()["Auditor"])
        hold = self.hold("withdraw")
        with held_before(package_views, "stamp", hold):
            withdraw = self.call("withdraw", "post", f"/api/evidence-packages/{self.package.pk}/withdraw/",
                                 {"reason": "Scope changed"})
            self.assertTrue(hold.reached.wait(30), "the withdrawal never took the package")
            issue = self.call("issue", "post", "/api/package-grants/", {
                "package": self.package.pk, "user": auditor.pk,
                "expires_at": (timezone.now() + timezone.timedelta(days=30)).isoformat()})
            waited = self.waits_for_a_lock(issue)
            hold.release()
            withdrawn, refused = withdraw.outcome(), issue.outcome()
        self.assertTrue(waited, "the issue went ahead while the withdrawal held the package")
        self.assertEqual(withdrawn.status_code, 200, withdrawn.data)
        self.assertEqual(refused.status_code, 400, refused.data)
        self.assertFalse(PackageGrant.objects.filter(package=self.package, revoked_at__isnull=True).exists())


@skipUnless(connection.vendor == "postgresql", "two connections that wait for each other need PostgreSQL")
class AttachAgainstAcceptTests(TwoConnectionBase):
    def test_the_attach_waits_for_the_accept_and_is_refused(self):
        sealed = self.as_manager().post(self.seal_url, {"assertion": ASSERTION}, format="json")
        self.assertEqual(sealed.status_code, 200, sealed.data)
        client = self.as_manager()
        line = client.post("/api/pbc-requests/", {"package": self.package.pk, "title": "Termination tickets"},
                           format="json")
        self.assertEqual(line.status_code, 201, line.data)
        lid = line.data["id"]
        first = client.post("/api/pbc-items/", {"request": lid, "document": self.extra.pk}, format="json")
        self.assertEqual(first.status_code, 201, first.data)
        provided = client.post(f"/api/pbc-requests/{lid}/provide/", {"response_note": "Attached."}, format="json")
        self.assertEqual(provided.status_code, 200, provided.data)
        later = make_doc(self.inner, self.owner, name="Ticket export", content=b"tickets")

        hold = self.hold("accept")
        with held_before(pbc_views, "stamp", hold):
            accept = self.call("accept", "post", f"/api/pbc-requests/{lid}/accept/")
            self.assertTrue(hold.reached.wait(30), "the accept never took the request")
            attach = self.call("attach", "post", "/api/pbc-items/", {"request": lid, "document": later.pk})
            waited = self.waits_for_a_lock(attach)
            hold.release()
            accepted, refused = accept.outcome(), attach.outcome()
        self.assertTrue(waited, "the attach went ahead while the accept held the request")
        self.assertEqual(accepted.status_code, 200, accepted.data)
        self.assertEqual(refused.status_code, 400, refused.data)
        self.assertEqual(PbcRequest.objects.get(pk=lid).status, PbcRequest.Status.ACCEPTED)
        self.assertEqual(list(PbcItem.objects.filter(request_id=lid).values_list("document_id", flat=True)),
                         [self.extra.pk])
        self.assertTrue(Document.objects.filter(pk=later.pk).exists())


@skipUnless(connection.vendor == "postgresql", "two connections that wait for each other need PostgreSQL")
class RequestListAgainstWithdrawalTests(TwoConnectionBase):
    """Phase B fix round (B-K2): while a withdrawal holds the package, every request-list write waits for it and then
    finds the list closed (or the auditor's grant revoked). Before, each went ahead without waiting."""

    def setUp(self):
        super().setUp()
        from .tests_review_095om_deletion_locks import Call

        self.Call = Call
        sealed = self.as_manager().post(self.seal_url, {"assertion": ASSERTION}, format="json")
        self.assertEqual(sealed.status_code, 200, sealed.data)
        self.auditor = make_user("aria", make_roles()["Auditor"])
        issued = self.as_manager().post("/api/package-grants/", {
            "package": self.package.pk, "user": self.auditor.pk,
            "expires_at": (timezone.now() + timezone.timedelta(days=30)).isoformat()}, format="json")
        self.assertEqual(issued.status_code, 201, issued.data)
        line = self.as_manager().post("/api/pbc-requests/", {"package": self.package.pk, "title": "Leaver tickets"},
                                      format="json")
        self.assertEqual(line.status_code, 201, line.data)
        self.lid = line.data["id"]

    def as_auditor(self, name, method, path, data=None):
        request = self.Call(name, self.auditor, method, path, data)
        self._calls.append(request)
        request.start()
        return request

    def against_withdrawal(self, start):
        hold = self.hold("withdraw")
        with held_before(package_views, "stamp", hold):
            withdraw = self.call("withdraw", "post", f"/api/evidence-packages/{self.package.pk}/withdraw/",
                                 {"reason": "Scope changed"})
            self.assertTrue(hold.reached.wait(30), "the withdrawal never took the package")
            write = start()
            waited = self.waits_for_a_lock(write)
            hold.release()
            withdrawn, refused = withdraw.outcome(), write.outcome()
        self.assertTrue(waited, "the write went ahead while the withdrawal held the package")
        self.assertEqual(withdrawn.status_code, 200, withdrawn.data)
        self.assertIn(refused.status_code, (400, 403), refused.data)
        return refused

    def test_providing_waits_and_is_refused(self):
        refused = self.against_withdrawal(lambda: self.call(
            "provide", "post", f"/api/pbc-requests/{self.lid}/provide/", {"response_note": "Attached."}))
        self.assertEqual(refused.status_code, 400, refused.data)
        self.assertEqual(PbcRequest.objects.get(pk=self.lid).status, PbcRequest.Status.OPEN)

    def test_an_auditors_accept_waits_and_is_refused(self):
        provided = self.as_manager().post(f"/api/pbc-requests/{self.lid}/provide/", {"response_note": "Attached."},
                                          format="json")
        self.assertEqual(provided.status_code, 200, provided.data)
        self.against_withdrawal(lambda: self.as_auditor("accept", "post", f"/api/pbc-requests/{self.lid}/accept/"))
        self.assertEqual(PbcRequest.objects.get(pk=self.lid).status, PbcRequest.Status.PROVIDED)

    def test_an_attach_waits_and_is_refused(self):
        refused = self.against_withdrawal(lambda: self.call(
            "attach", "post", "/api/pbc-items/", {"request": self.lid, "document": self.extra.pk}))
        self.assertEqual(refused.status_code, 400, refused.data)
        self.assertFalse(PbcItem.objects.filter(request_id=self.lid).exists())

    def test_an_auditors_new_request_waits_and_is_refused(self):
        refused = self.against_withdrawal(lambda: self.as_auditor(
            "raise", "post", "/api/pbc-requests/", {"package": self.package.pk, "title": "Joiner tickets"}))
        self.assertEqual(refused.status_code, 400, refused.data)
        self.assertFalse(PbcRequest.objects.filter(title="Joiner tickets").exists())
