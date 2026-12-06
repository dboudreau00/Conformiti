import json

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from attestations.models import EvidencePackage, PackageControl
from attestations.tests import ASSERTION, PackageTestBase
from compliance.models import ControlEvidence
from testutils import make_doc


class RollForwardTests(PackageTestBase):
    def setUp(self):
        super().setUp()
        self.add_control()
        self.add_control(self.tree.c2)
        row = PackageControl.objects.get(package=self.package, control=self.tree.c1)
        row.design_conclusion = PackageControl.Conclusion.EXCEPTIONS
        row.auditor_note = "Two leavers kept access for a week."
        row.save()
        self.seal()

    def roll(self, **body):
        return self.manager_client.post(f"/api/evidence-packages/{self.package.pk}/roll_forward/",
                                        body, format="json")

    def test_rolling_forward_opens_a_draft_with_todays_evidence_and_the_link_back(self):
        self.doc.file.save("v2.txt", SimpleUploadedFile("v2.txt", b"policy v2"), save=True)
        self.doc.version = 2
        self.doc.save()
        extra = make_doc(self.tree.ctrl1, owner=self.owner, name="Access review Q4", content=b"review")
        ControlEvidence.objects.create(control=self.tree.c1, document=extra, linked_by=self.manager)

        r = self.roll(name="SOC 2 fieldwork FY27")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["status"], "draft")
        self.assertEqual(r.data["prior_package"], self.package.pk)
        self.assertEqual(r.data["prior_package_name"], "SOC 2 fieldwork")
        self.assertEqual(r.data["control_count"], 2)
        self.assertEqual(r.data["skipped"], [])
        new = EvidencePackage.objects.get(pk=r.data["id"])
        self.assertEqual((new.engagement, new.audit_firm, new.assurance_type),
                         (self.package.engagement, self.package.audit_firm, self.package.assurance_type))
        first = new.controls.get(control=self.tree.c1)
        self.assertEqual(first.design_conclusion, "pending")
        self.assertEqual(sorted(e.document_name for e in first.evidence.all()),
                         ["Access Control Policy", "Access review Q4"])
        self.assertEqual(first.evidence.get(document=self.doc).pinned_version, 2)
        me = self.manager_client.get(f"/api/evidence-packages/{self.package.pk}/").data
        self.assertEqual(me["successors"][0]["id"], new.pk)

    def test_the_diff_reads_from_snapshots(self):
        self.doc.file.save("v2.txt", SimpleUploadedFile("v2.txt", b"policy v2"), save=True)
        new_id = self.roll().data["id"]
        PackageControl.objects.get(package_id=new_id, control=self.tree.c2).delete()
        d = self.manager_client.get(f"/api/evidence-packages/{new_id}/diff/").data
        self.assertEqual(d["prior"]["id"], self.package.pk)
        self.assertEqual(d["prior"]["manifest_sha256"], self.package.manifest_sha256)
        self.assertEqual(d["totals"]["controls_removed"], 1)
        self.assertEqual(d["controls"]["removed"][0]["control_ref"], "TC1.2")
        kept = d["controls"]["kept"][0]
        self.assertEqual(kept["control_ref"], "TC1.1")
        self.assertTrue(kept["prior_exception"])
        self.assertEqual(kept["prior_auditor_note"], "Two leavers kept access for a week.")
        self.assertEqual(len(kept["evidence"]["changed"]), 1)
        self.assertEqual(d["totals"]["prior_exceptions_open"], 1)
        r = self.manager_client.get(f"/api/evidence-packages/{self.package.pk}/diff/")
        self.assertEqual(r.status_code, 400)

    def test_a_prior_exception_stays_open_while_either_conclusion_still_notes_one(self):
        new_id = self.roll().data["id"]
        row = PackageControl.objects.get(package_id=new_id, control=self.tree.c1)

        def open_count():
            d = self.manager_client.get(f"/api/evidence-packages/{new_id}/diff/").data
            return d["totals"]["prior_exceptions_open"]

        self.assertEqual(open_count(), 1)
        row.design_conclusion = "no_exceptions"
        row.operating_conclusion = "exceptions"
        row.save()
        self.assertEqual(open_count(), 1)
        row.operating_conclusion = "no_exceptions"
        row.save()
        self.assertEqual(open_count(), 0)

    def test_a_control_dropped_this_year_keeps_its_prior_exception_in_the_count(self):
        # Review 2026-12-06, F3: the only prior exception sat on a control that left scope, and the card said
        # "None last year". Last year's TC1.2 also noted one, kept this year and not yet concluded.
        PackageControl.objects.filter(package=self.package, control=self.tree.c2).update(
            operating_conclusion=PackageControl.Conclusion.EXCEPTIONS)
        new_id = self.roll().data["id"]
        PackageControl.objects.get(package_id=new_id, control=self.tree.c1).delete()

        d = self.manager_client.get(f"/api/evidence-packages/{new_id}/diff/").data
        self.assertEqual(d["totals"]["prior_exceptions"], 2)
        self.assertEqual(d["totals"]["prior_exceptions_dropped"], 1)
        self.assertEqual(d["totals"]["prior_exceptions_open"], 1)
        dropped = d["controls"]["removed"][0]
        self.assertEqual((dropped["control_ref"], dropped["prior_exception"]), ("TC1.1", True))
        self.assertTrue(d["controls"]["kept"][0]["prior_exception"])

        # The kept control's conclusion this year decides its own open state, whatever happened to the dropped one.
        row = PackageControl.objects.get(package_id=new_id, control=self.tree.c2)
        row.design_conclusion = row.operating_conclusion = "no_exceptions"
        row.save()
        d = self.manager_client.get(f"/api/evidence-packages/{new_id}/diff/").data
        self.assertEqual((d["totals"]["prior_exceptions"], d["totals"]["prior_exceptions_dropped"],
                          d["totals"]["prior_exceptions_open"]), (2, 1, 0))

    def test_a_grantee_of_the_successor_is_offered_no_link_or_comparison_it_cannot_open(self):
        # Review 2026-12-06, F1. The predecessor's id and name stay: the sealed manifest this auditor downloads
        # carries both. What goes is the link and the comparison, which the API would refuse.
        new_id = self.roll().data["id"]
        self.assertEqual(self.manager_client.post(f"/api/evidence-packages/{new_id}/seal/",
                                                  {"assertion": ASSERTION}, format="json").status_code, 200)

        def issue(package_id):
            r = self.manager_client.post("/api/package-grants/", {
                "package": package_id, "user": self.auditor.pk,
                "expires_at": (timezone.now() + timezone.timedelta(days=30)).isoformat(),
            }, format="json")
            self.assertEqual(r.status_code, 201, r.data)

        issue(new_id)
        auditor = self.client_for(self.auditor)
        detail = auditor.get(f"/api/evidence-packages/{new_id}/").data
        listed = auditor.get("/api/evidence-packages/").data
        listed = next(p for p in listed.get("results", listed) if p["id"] == new_id)
        for body in (detail, listed):
            self.assertFalse(body["prior_package_readable"])
            self.assertEqual(body["prior_package_name"], "SOC 2 fieldwork")
        manifest = json.loads(auditor.get(f"/api/evidence-packages/{new_id}/manifest/").content)
        self.assertEqual(manifest["package"]["prior"]["name"], "SOC 2 fieldwork")
        self.assertEqual(auditor.get(f"/api/evidence-packages/{new_id}/diff/").status_code, 403)

        issue(self.package.pk)
        self.assertTrue(auditor.get(f"/api/evidence-packages/{new_id}/").data["prior_package_readable"])
        self.assertEqual(auditor.get(f"/api/evidence-packages/{new_id}/diff/").status_code, 200)
        self.assertTrue(self.manager_client.get(f"/api/evidence-packages/{new_id}/").data["prior_package_readable"])

    def test_the_sealed_manifest_names_its_predecessor(self):
        new_id = self.roll().data["id"]
        r = self.manager_client.post(f"/api/evidence-packages/{new_id}/seal/",
                                     {"assertion": ASSERTION}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        manifest = json.loads(EvidencePackage.objects.get(pk=new_id).manifest_json)
        self.assertEqual(manifest["manifest_version"], 4)
        self.assertEqual(manifest["package"]["prior"]["id"], self.package.pk)
        self.assertEqual(manifest["package"]["prior"]["manifest_sha256"], self.package.manifest_sha256)
        self.assertNotIn("prior", json.loads(self.package.manifest_json)["package"])

    def test_predecessor_rules(self):
        # Only the frameworks capability rolls forward; a draft cannot be rolled from.
        self.assertEqual(self.client_for(self.viewer).post(
            f"/api/evidence-packages/{self.package.pk}/roll_forward/").status_code, 403)
        draft = EvidencePackage.objects.create(name="Draft", created_by=self.manager)
        self.assertEqual(self.manager_client.post(
            f"/api/evidence-packages/{draft.pk}/roll_forward/").status_code, 400)
        # prior_package is settable on a draft, must be sealed, and cannot loop.
        r = self.manager_client.patch(f"/api/evidence-packages/{draft.pk}/",
                                      {"prior_package": self.package.pk}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        other = EvidencePackage.objects.create(name="Other draft", created_by=self.manager)
        self.assertEqual(self.manager_client.patch(f"/api/evidence-packages/{draft.pk}/",
                                                   {"prior_package": other.pk}, format="json").status_code, 400)
        self.assertEqual(self.manager_client.patch(f"/api/evidence-packages/{draft.pk}/",
                                                   {"prior_package": draft.pk}, format="json").status_code, 400)
        # The auditor cannot read a draft's diff against a package they were not issued.
        self.assertEqual(self.client_for(self.auditor).get(
            f"/api/evidence-packages/{draft.pk}/diff/").status_code, 404)
