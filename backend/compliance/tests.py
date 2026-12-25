import csv
import io
import json
import os
from datetime import timedelta
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from audit.models import AuditLog
from compliance import scoring
from compliance.models import Control, ControlEvidence, ControlMapping, Framework
from documents.access import accessible_folder_ids
from documents.models import EDIT, VIEW, Document, Folder
from governance.models import Risk
from testutils import APITestBase, grant, make_doc


class ControlApiTests(APITestBase):
    def test_controls_are_readable_by_everyone_but_only_managers_patch(self):
        c = self.client_for(self.viewer)
        self.assertEqual(c.get("/api/controls/").status_code, 200)
        self.assertEqual(c.get(f"/api/frameworks/{self.tree.framework.key}/controls/").status_code, 200)
        self.assertEqual(c.patch(f"/api/controls/{self.tree.c1.pk}/", {"status": "implemented"}, format="json").status_code, 403)
        m = self.client_for(self.manager)
        r = m.patch(f"/api/controls/{self.tree.c1.pk}/", {"status": "implemented", "owner": self.owner.pk}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["owner_name"], "Owen Tester")
        self.assertEqual(m.post("/api/controls/", {"control_id": "X"}, format="json").status_code, 405)
        self.assertEqual(m.delete(f"/api/controls/{self.tree.c1.pk}/").status_code, 405)
        m.patch(f"/api/controls/{self.tree.c1.pk}/", {"control_id": "HACK", "title": "x"}, format="json")
        self.assertEqual(Control.objects.get(pk=self.tree.c1.pk).control_id, "TC1.1")

    def test_framework_counts(self):
        r = self.client_for(self.viewer).get("/api/frameworks/")
        fw = r.data["results"][0]
        self.assertEqual(fw["control_count"], 2)
        self.assertEqual(fw["implemented_count"], 0)


class EvidenceMappingTests(APITestBase):
    def setUp(self):
        super().setUp()
        self.doc = make_doc(self.tree.ctrl1, self.owner, name="ACP")

    def test_counts_respect_folder_visibility(self):
        ControlEvidence.objects.create(control=self.tree.c1, document=self.doc, linked_by=self.manager)
        vis = self.client_for(self.viewer).get(f"/api/controls/{self.tree.c1.pk}/").data
        self.assertEqual(vis["evidence_count"], 0)
        self.assertEqual(self.client_for(self.viewer).get("/api/control-evidence/").data["count"], 0)
        grant(self.tree.ctrl1, user=self.viewer, level=VIEW)
        vis = self.client_for(self.viewer).get(f"/api/controls/{self.tree.c1.pk}/").data
        self.assertEqual(vis["evidence_count"], 1)
        rows = self.client_for(self.viewer).get("/api/control-evidence/").data["results"]
        self.assertEqual(len(rows), 1)
        self.assertFalse(rows[0]["can_unlink"])

    def test_link_requires_edit_or_framework_capability(self):
        payload = {"control": self.tree.c2.pk, "document": self.doc.pk, "note": "covers it"}
        # A document the caller cannot see is answered as a missing id (0.9.5ol): a 403 would say that it exists.
        self.assertEqual(self.client_for(self.viewer).post("/api/control-evidence/", payload, format="json").status_code, 400)
        grant(self.tree.ctrl1, user=self.viewer, level=VIEW)
        self.assertEqual(self.client_for(self.viewer).post("/api/control-evidence/", payload, format="json").status_code, 403)
        grant(self.tree.ctrl1, user=self.viewer, level=EDIT)
        r = self.client_for(self.viewer).post("/api/control-evidence/", payload, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertTrue(r.data["can_unlink"])
        self.assertEqual(ControlEvidence.objects.get(pk=r.data["id"]).linked_by, self.viewer)
        self.assertEqual(self.client_for(self.viewer).post("/api/control-evidence/", payload, format="json").status_code, 400)
        # An external auditor is refused this route outright, grant or no grant (accounts/permissions.py).
        grant(self.tree.ctrl1, user=self.auditor, level=EDIT)
        self.assertEqual(self.client_for(self.auditor).get(f"/api/control-evidence/{r.data['id']}/").status_code, 403)
        self.assertEqual(self.client_for(self.auditor).delete(f"/api/control-evidence/{r.data['id']}/").status_code, 403)
        self.assertEqual(self.client_for(self.manager).delete(f"/api/control-evidence/{r.data['id']}/").status_code, 204)
        self.assertEqual(self.client_for(self.manager).patch(f"/api/control-evidence/{r.data['id']}/", {"note": "x"}, format="json").status_code, 405)

    def test_bulk_attach_reports_skips(self):
        hidden = make_doc(self.tree.ctrl2, self.manager, name="hidden")
        grant(self.tree.ctrl1, user=self.owner, level=EDIT)
        ControlEvidence.objects.create(control=self.tree.c1, document=self.doc, linked_by=self.manager)
        r = self.client_for(self.owner).post("/api/control-evidence/bulk/", {
            "control": self.tree.c1.pk, "documents": [self.doc.pk, hidden.pk, 424242], "note": "audit prep",
        }, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["created"], [])
        reasons = {s["document"]: s["reason"] for s in r.data["skipped"]}
        self.assertEqual(reasons[self.doc.pk], "already linked")
        self.assertEqual(reasons[hidden.pk], "not found or not visible")
        self.assertEqual(reasons[424242], "not found or not visible")
        r = self.client_for(self.owner).post("/api/control-evidence/bulk/", {"control": self.tree.c2.pk, "documents": [self.doc.pk]}, format="json")
        self.assertEqual(len(r.data["created"]), 1)
        self.assertEqual(self.client_for(self.owner).post("/api/control-evidence/bulk/", {"control": 0, "documents": [1]}, format="json").status_code, 400)

    def test_bulk_attach_validates_the_id_list(self):
        grant(self.tree.ctrl1, user=self.owner, level=EDIT)
        post = lambda docs: self.client_for(self.owner).post(
            "/api/control-evidence/bulk/", {"control": self.tree.c2.pk, "documents": docs}, format="json")
        too_big = [2 ** 63, 2 ** 70, -2 ** 70, str(2 ** 80)]
        for bad in (["abc"], [[1]], [None], [True], [{"id": 1}], list(range(1, 502)),
                    *([big] for big in too_big)):
            with self.subTest(bad=str(bad)[:30]):
                self.assertEqual(post(bad).status_code, 400)
        r = post([str(self.doc.pk), self.doc.pk])
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(len(r.data["created"]), 1)
        self.assertEqual(r.data["skipped"], [])

    def test_choices_says_when_it_held_documents_back(self):
        from compliance import views as compliance_views

        make_doc(self.tree.ctrl2, self.manager, name="Other")
        grant(self.tree.ctrl1, user=self.viewer, level=VIEW)
        grant(self.tree.ctrl2, user=self.viewer, level=VIEW)
        c = self.client_for(self.viewer)
        r = c.get("/api/control-evidence/choices/")
        self.assertEqual(r.status_code, 200)
        self.assertIs(r.data["documents_truncated"], False)
        total = len(r.data["documents"])
        self.assertGreaterEqual(total, 2)
        with mock.patch.object(compliance_views, "CHOICES_DOCUMENT_CAP", total):
            r = c.get("/api/control-evidence/choices/")
            self.assertIs(r.data["documents_truncated"], False)
            self.assertEqual(len(r.data["documents"]), total)
        with mock.patch.object(compliance_views, "CHOICES_DOCUMENT_CAP", total - 1):
            r = c.get("/api/control-evidence/choices/")
            self.assertIs(r.data["documents_truncated"], True)
            self.assertEqual(len(r.data["documents"]), total - 1)

    def test_choices_only_lists_visible_documents(self):
        make_doc(self.tree.ctrl2, self.manager, name="Other")
        grant(self.tree.ctrl1, user=self.viewer, level=VIEW)
        data = self.client_for(self.viewer).get("/api/control-evidence/choices/").data
        self.assertEqual([d["name"] for d in data["documents"]], ["ACP"])
        self.assertEqual(len(data["controls"]), 2)


class SeedTests(APITestBase):
    def test_seed_frameworks_is_idempotent_and_matches_the_documented_counts(self):
        call_command("seed_frameworks", "--with-folders", verbosity=0, stdout=StringIO())
        counts = {
            fw.key: Control.objects.filter(category__framework=fw).count()
            for fw in Framework.objects.exclude(key="tfw")
        }
        self.assertEqual(counts, {"soc2": 61, "iso27001": 93, "pci_dss_v4": 63})
        folders_before = Folder.objects.count()
        call_command("seed_frameworks", "--with-folders", verbosity=0, stdout=StringIO())
        self.assertEqual(Folder.objects.count(), folders_before)
        self.assertEqual(sum(counts.values()), 217)
        real = Folder.objects.filter(control__isnull=False).exclude(control__category__framework__key="tfw")
        self.assertEqual(real.count(), 217)
        self.assertEqual(Folder.objects.filter(is_framework_root=True).count(), 4)  # 3 real + the test one
        self.assertFalse(Folder.objects.filter(is_framework_root=True, name__contains="/").exists())

    def _theme_with_a_soc2_criterion(self):
        """A shipped theme that lists a SOC 2 criterion, and the controls the file puts in it."""
        from compliance.management.commands.seed_frameworks import DATA_DIR

        call_command("seed_frameworks", verbosity=0, stdout=StringIO())
        with open(os.path.join(DATA_DIR, "crosswalk.json"), encoding="utf-8") as fh:
            entry = next(m for m in json.load(fh)["mappings"] if m.get("soc2"))
        theme = ControlMapping.objects.get(theme=entry["theme"])
        shipped = set(theme.controls.values_list("pk", flat=True))
        self.assertTrue(shipped)
        return entry, theme, shipped

    def test_the_core_framework_keys_are_the_keys_the_data_files_carry(self):
        from compliance.management.commands.seed_frameworks import CORE_FRAMEWORK_KEYS, DATA_DIR, DATA_FILES

        keys = []
        for name in DATA_FILES:
            with open(os.path.join(DATA_DIR, name), encoding="utf-8") as fh:
                keys.append(json.load(fh)["key"])
        self.assertEqual(tuple(keys), CORE_FRAMEWORK_KEYS)

    def test_a_reseed_keeps_what_another_library_put_in_a_theme(self):
        entry, theme, shipped = self._theme_with_a_soc2_criterion()
        other = Framework.objects.create(key="other_lib", name="Other library")
        category = other.categories.create(key="ol", name="Other library controls")
        mine = Control.objects.create(category=category, control_id="OL-1", title="A control of another library")
        clash = Control.objects.create(category=category, control_id=entry["soc2"][0],
                                       title="Same number, another library")
        theme.controls.add(mine)

        call_command("seed_frameworks", verbosity=0, stdout=StringIO())

        linked = set(ControlMapping.objects.get(pk=theme.pk).controls.values_list("pk", flat=True))
        self.assertIn(mine.pk, linked, "a link this command did not make is not its to drop")
        self.assertNotIn(clash.pk, linked, "a matching clause number in another library is not the same control")
        self.assertEqual(linked - {mine.pk}, shipped, "the shipped libraries keep exactly what the file lists")

    def test_a_reseed_still_corrects_the_shipped_libraries_own_links(self):
        _entry, theme, shipped = self._theme_with_a_soc2_criterion()
        stray = Control.objects.filter(category__framework__key="soc2").exclude(pk__in=shipped).first()
        theme.controls.add(stray)

        call_command("seed_frameworks", verbosity=0, stdout=StringIO())

        linked = set(ControlMapping.objects.get(pk=theme.pk).controls.values_list("pk", flat=True))
        self.assertNotIn(stray.pk, linked)
        self.assertEqual(linked, shipped)


class ReadinessScoringTests(APITestBase):
    def setUp(self):
        super().setUp()
        self.control = self.tree.c1
        self.today = timezone.localdate()

    def _perfect(self):
        """Implemented, owned, one approved document due in 90 days, tested 10 days ago, no open risks."""
        self.control.status = "implemented"
        self.control.owner = self.owner
        self.control.last_tested_on = self.today - timedelta(days=10)
        self.control.save()
        doc = make_doc(self.tree.ctrl1, owner=self.owner, name="Policy", days=90)
        ControlEvidence.objects.create(control=self.control, document=doc, linked_by=self.manager)
        return doc

    def _score(self, user=None):
        control = scoring.annotate(
            Control.objects.filter(pk=self.control.pk), user or self.admin
        ).get()
        return scoring.score_control(control, user or self.admin)

    def test_a_fully_evidenced_control_scores_one_hundred(self):
        self._perfect()
        result = self._score()
        self.assertEqual(result["score"], 100)
        self.assertEqual(result["band"], "ready")
        self.assertIsNone(result["next_best_action"])

    def test_each_missing_signal_costs_exactly_its_weight(self):
        doc = self._perfect()
        self.assertEqual(self._score()["score"], 100)

        self.control.owner = None
        self.control.save()
        self.assertEqual(self._score()["score"], 90, "owner is worth 10")

        self.control.last_tested_on = None
        self.control.save()
        self.assertEqual(self._score()["score"], 75, "testing is worth 15")

        ControlEvidence.objects.all().delete()
        doc.delete()
        # evidence (20) and freshness (20) both fall away together
        self.assertEqual(self._score()["score"], 35)

        self.control.status = "in_progress"
        self.control.save()
        self.assertEqual(self._score()["score"], 14)

    def test_not_applicable_controls_are_unscored_and_excluded(self):
        self.control.status = "not_applicable"
        self.control.save()
        result = self._score()
        self.assertIsNone(result["score"])
        self.assertEqual(result["band"], "not_applicable")
        self.assertEqual(result["band_label"], "Excluded")

    def test_freshness_grades_on_the_freshest_approved_document(self):
        self._perfect()
        stale = make_doc(self.tree.ctrl1, owner=self.owner, name="Old policy", days=-400)
        ControlEvidence.objects.create(control=self.control, document=stale, linked_by=self.manager)
        self.assertEqual(self._score()["score"], 100)

    def test_evidence_with_no_review_schedule_scores_zero_freshness(self):
        self.control.status = "implemented"
        self.control.owner = self.owner
        self.control.last_tested_on = self.today
        self.control.save()
        doc = make_doc(self.tree.ctrl1, owner=self.owner, name="Undated", cadence="none")
        Document.objects.filter(pk=doc.pk).update(next_review_date=None)
        ControlEvidence.objects.create(control=self.control, document=doc, linked_by=self.manager)
        result = self._score()
        self.assertEqual(result["score"], 80)
        freshness = next(c for c in result["components"] if c["key"] == "freshness")
        self.assertEqual(freshness["points"], 0)
        self.assertEqual(freshness["detail"], "No review date.")

    def test_readiness_details_agree_with_a_count_of_one_day(self):
        self._perfect()
        doc = Document.objects.get(name="Policy")
        Document.objects.filter(pk=doc.pk).update(next_review_date=self.today + timedelta(days=1))
        Control.objects.filter(pk=self.control.pk).update(last_tested_on=self.today - timedelta(days=1))
        self.control.refresh_from_db()
        details = {c["key"]: c["detail"] for c in self._score()["components"]}
        self.assertEqual(details["freshness"], "Due in 1 day.")
        self.assertEqual(details["testing"], "Tested 1 day ago.")
        self.assertEqual(details["evidence"], "1 document linked as evidence.")
        Document.objects.filter(pk=doc.pk).update(next_review_date=self.today - timedelta(days=1))
        details = {c["key"]: c["detail"] for c in self._score()["components"]}
        self.assertEqual(details["freshness"], "Was due 1 day ago.")

    def test_overdue_evidence_loses_freshness_by_degrees(self):
        self._perfect()
        doc = Document.objects.get(name="Policy")
        for days, expected in [(10, 95), (-10, 88), (-400, 80)]:
            Document.objects.filter(pk=doc.pk).update(
                next_review_date=self.today + timedelta(days=days))
            self.assertEqual(self._score()["score"], expected, f"{days} days")

    def test_open_risks_subtract_and_the_score_floors_at_zero(self):
        self._perfect()
        # Two evidence links AND two risks: the only shape that catches a dropped distinct=True.
        second = make_doc(self.tree.ctrl1, owner=self.owner, name="Second policy", days=90)
        ControlEvidence.objects.create(control=self.control, document=second, linked_by=self.manager)
        Risk.objects.create(title="Gap one", control=self.control, status="open")
        self.assertEqual(self._score()["score"], 90, "one risk costs half the penalty")
        Risk.objects.create(title="Gap two", control=self.control, status="mitigating")
        self.assertEqual(self._score()["score"], 80, "two or more costs all of it")

        bare = self.tree.c2
        Risk.objects.create(title="Gap three", control=bare, status="open")
        Risk.objects.create(title="Gap four", control=bare, status="open")
        scored = scoring.score_control(
            scoring.annotate(Control.objects.filter(pk=bare.pk), self.admin).get(), self.admin)
        self.assertEqual(scored["score"], 0, "the score never goes negative")

    def test_closed_risks_do_not_count_against_a_control(self):
        self._perfect()
        Risk.objects.create(title="Closed gap", control=self.control, status="closed")
        Risk.objects.create(title="Accepted gap", control=self.control, status="accepted")
        self.assertEqual(self._score()["score"], 100)

    def test_evidence_components_respect_folder_visibility(self):
        self._perfect()
        self.assertEqual(self._score(self.admin)["score"], 100)
        # The auditor holds no folder grants, so the evidence must not reach their score.
        self.assertEqual(accessible_folder_ids(self.auditor), set())
        self.assertEqual(self._score(self.auditor)["score"], 60)

    def test_weights_are_normalised_so_doubling_them_changes_nothing(self):
        self._perfect()
        base = self._score()["score"]
        doubled = {k: v * 2 for k, v in scoring.DEFAULT_WEIGHTS.items()}
        with override_settings(READINESS_WEIGHTS=doubled):
            self.assertEqual(self._score()["score"], base)

    def test_a_partial_weight_override_merges_over_the_defaults(self):
        self._perfect()
        with override_settings(READINESS_WEIGHTS={"owner": 0}):
            result = self._score()
            self.assertEqual(result["score"], 100, "the other five still sum to the whole")
            owner = next(c for c in result["components"] if c["key"] == "owner")
            self.assertEqual(owner["weight"], 0)

    def test_bands_are_configurable(self):
        self._perfect()
        self.control.owner = None
        self.control.save()
        self.assertEqual(self._score()["band"], "ready")   # 90 with 40,70,90
        with override_settings(READINESS_BANDS=[50, 80, 95]):
            self.assertEqual(self._score()["band"], "nearly")

    def test_band_labels_are_honest_and_do_not_collide_with_statuses(self):
        labels = set(scoring.BAND_LABELS.values())
        self.assertNotIn("Not started", labels)
        self.assertNotIn("Not applicable", labels)
        self.assertNotIn("Unscored", labels)
        self.assertEqual(scoring.BAND_LABELS["not_started"], "Not ready")

    def test_a_low_but_real_score_is_not_labelled_as_having_none(self):
        self.control.status = "implemented"   # 35 of 100
        self.control.save()
        result = self._score()
        self.assertEqual(result["score"], 35)
        self.assertEqual(result["band_label"], "Not ready")
        self.assertIsNotNone(result["score"], "only not_applicable is unscored")

    def test_the_breakdown_endpoint_explains_every_component(self):
        self._perfect()
        self.control.owner = None
        self.control.save()
        r = self.client_for(self.manager).get(f"/api/controls/{self.control.pk}/readiness/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["score"], 90)
        keys = [c["key"] for c in r.data["components"]]
        self.assertEqual(keys, ["implementation", "owner", "evidence", "freshness", "testing"])
        self.assertTrue(all(c["detail"] for c in r.data["components"]))
        self.assertEqual(r.data["next_best_action"], "Assign an owner.")

    def test_the_next_best_action_is_the_biggest_gap_not_the_first(self):
        self._perfect()
        doc = Document.objects.get(name="Policy")
        Document.objects.filter(pk=doc.pk).update(
            next_review_date=self.today + timedelta(days=10))  # freshness 15/20
        self.control.last_tested_on = None                      # testing 0/15
        self.control.save()
        self.assertEqual(self._score()["next_best_action"],
                         "Record a test date for this control.")

    def test_the_register_reports_the_score_without_a_query_per_row(self):
        self._perfect()
        c = self.client_for(self.manager)
        with self.assertNumQueries(4):
            r = c.get("/api/controls/")
        row = next(x for x in r.data["results"] if x["id"] == self.control.pk)
        self.assertEqual(row["readiness_score"], 100)
        self.assertEqual(row["readiness_band_label"], "Ready")

    def test_recording_a_test_stamps_who_and_when_and_audits_it(self):
        c = self.client_for(self.manager)
        r = c.patch(f"/api/controls/{self.control.pk}/",
                    {"last_tested_on": str(self.today)}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.control.refresh_from_db()
        self.assertEqual(self.control.last_tested_by, self.manager)
        self.assertIsNotNone(self.control.last_tested_recorded_at)
        # The middleware also logs the PATCH (field names only); the row that matters names the old and new dates.
        self.assertTrue(
            AuditLog.objects.filter(object_type="controls",
                                    detail__contains="last test date changed from never to").exists(),
            [e.detail for e in AuditLog.objects.filter(object_type="controls")])

    def test_a_future_test_date_and_a_silly_interval_are_refused(self):
        c = self.client_for(self.manager)
        r = c.patch(f"/api/controls/{self.control.pk}/",
                    {"last_tested_on": str(self.today + timedelta(days=1))}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("last_tested_on", r.data)
        r = c.patch(f"/api/controls/{self.control.pk}/",
                    {"test_interval_days": 0}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_the_export_carries_the_score_the_band_and_the_test_date(self):
        self._perfect()
        r = self.client_for(self.manager).get("/api/controls/export/")
        self.assertEqual(r.status_code, 200)
        body = r.content.decode("utf-8")
        header = body.splitlines()[0]
        for column in ("Readiness", "Band", "Last tested"):
            self.assertIn(column, header)
        self.assertIn("Ready", body)

    def test_the_export_follows_the_register_search_box(self):
        c = self.client_for(self.manager)
        everything = list(csv.reader(io.StringIO(c.get("/api/controls/export/").content.decode("utf-8"))))
        ids = [row[everything[0].index("Control ID")] for row in everything[1:]]
        self.assertGreater(len(ids), 1)
        keep = Control.objects.get(pk=self.tree.c1.pk)
        shown = f"{keep.control_id} {keep.title}"
        for term in (keep.control_id, f"  {shown.upper()}  ", shown[2:12]):
            with self.subTest(term=term):
                rows = list(csv.reader(io.StringIO(
                    c.get("/api/controls/export/", {"q": term}).content.decode("utf-8"))))
                got = [r[rows[0].index("Control ID")] for r in rows[1:]]
                self.assertIn(keep.control_id, got)
                self.assertLessEqual(len(got), len(ids))
        none = list(csv.reader(io.StringIO(
            c.get("/api/controls/export/", {"q": "zz-no-such-control"}).content.decode("utf-8"))))
        self.assertEqual(len(none), 1)   # the header row alone

    def test_the_crosswalk_does_not_score_and_does_not_regress_into_n_plus_one(self):
        self._perfect()
        mapping = ControlMapping.objects.create(theme="Access control")
        mapping.controls.add(self.tree.c1, self.tree.c2)
        c = self.client_for(self.manager)
        with self.assertNumQueries(5):
            r = c.get("/api/crosswalk/")
        control = r.data["results"][0]["controls"][0]
        self.assertNotIn("readiness_score", control)


class NamelessAccountTests(APITestBase):
    def test_a_nameless_account_is_named_by_its_username(self):
        from testutils import make_user

        root = make_user("rootadmin", self.roles["Administrator"], superuser=True,
                         first_name="", last_name="")
        c = self.client_for(root)
        r = c.patch(f"/api/controls/{self.tree.c1.pk}/",
                    {"owner": root.pk, "last_tested_on": str(timezone.localdate())}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["owner_name"], "rootadmin")
        self.assertEqual(r.data["last_tested_by_name"], "rootadmin")
        doc = make_doc(self.tree.ctrl1, root, name="Root policy")
        r = c.post("/api/control-evidence/", {"control": self.tree.c1.pk, "document": doc.pk}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["linked_by_name"], "rootadmin")

        rows = list(csv.reader(io.StringIO(c.get("/api/controls/export/").content.decode("utf-8"))))
        owner = rows[0].index("Owner")
        by_id = {row[rows[0].index("Control ID")]: row[owner] for row in rows[1:]}
        self.assertEqual(by_id, {"TC1.1": "rootadmin", "TC1.2": ""})
        self.assertEqual(c.get(f"/api/controls/{self.tree.c2.pk}/").data["owner_name"], "")


class FolderTreeFileTests(SimpleTestCase):
    def test_every_generated_text_file_is_written_with_lf(self):
        import tempfile

        from compliance.folder_tree import build_tree

        framework = {"key": "soc2", "name": "SOC 2", "version": "2017", "categories": [
            {"key": "CC1", "name": "CC1 - Control Environment", "controls": [
                {"control_id": "CC1.1", "title": "Integrity", "objective": "Show integrity."}]}]}
        with tempfile.TemporaryDirectory() as tmp:
            data = os.path.join(tmp, "data")
            os.makedirs(data)
            with open(os.path.join(data, "soc2.json"), "w", encoding="utf-8") as f:
                json.dump(framework, f)
            root = os.path.join(tmp, "tree")
            build_tree(root, data)
            for rel in ("README.md", "manifest.json",
                        "SOC2/CC1 - Control Environment/CC1.1 - Integrity/_control.md"):
                with open(os.path.join(root, *rel.split("/")), "rb") as f:
                    body = f.read()
                with self.subTest(file=rel):
                    self.assertIn(b"\n", body)
                    self.assertNotIn(b"\r", body)
