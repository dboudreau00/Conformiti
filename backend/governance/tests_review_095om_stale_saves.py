"""Phase B review (B-K2) of the 0.9.5om round, governance: an edit writes only the fields it sets (a scanner's quarantine
and another person's edit committed meanwhile stay), a replaced minutes file starts with a clean slate, and an access
review's snapshot counts grants in two queries, not two an account."""
from contextlib import contextmanager
from datetime import date
from unittest import mock

from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from documents.models import FolderPermission
from testutils import APITestBase, grant, make_user

from .models import AccessReview, AccessReviewItem, MeetingMinute, MeetingSeries, Risk
from .views import ChampionGroupViewSet, GroupMemberViewSet, MeetingMinuteViewSet, MeetingSeriesViewSet, RiskViewSet


@contextmanager
def committed_after_read(viewset, then):
    """Run ``then(instance)`` once, just after the view has read the row it is about to save."""
    original = viewset.get_object
    done = []

    def wrapper(view_self):
        instance = original(view_self)
        if not done:
            done.append(True)
            then(instance)
        return instance

    with mock.patch.object(viewset, "get_object", wrapper):
        yield


class MinuteTests(APITestBase):
    def setUp(self):
        super().setUp()
        self.series = MeetingSeries.objects.create(name="Security committee")
        self.minute = MeetingMinute(series=self.series, date=date(2026, 3, 1), title="Q1")
        self.minute.file.save("q1.txt", ContentFile(b"minutes"), save=False)
        self.minute.save()
        self.c = self.client_for(self.manager)
        self.url = f"/api/meeting-minutes/{self.minute.pk}/"

    def quarantine(self, minute=None):
        MeetingMinute.objects.filter(pk=self.minute.pk).update(
            scan_status="infected", scan_signature="Eicar-Test-Signature", quarantined_at=timezone.now())

    def test_an_edit_keeps_a_quarantine_recorded_meanwhile(self):
        with committed_after_read(MeetingMinuteViewSet, self.quarantine):
            r = self.c.patch(self.url, {"notes": "Agreed the plan."}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        row = MeetingMinute.objects.get(pk=self.minute.pk)
        self.assertEqual((row.notes, row.scan_status), ("Agreed the plan.", "infected"))
        self.assertIsNotNone(row.quarantined_at)
        self.assertEqual(self.c.get(f"{self.url}download/").status_code, 403)

    def test_a_replaced_file_is_not_held_for_the_one_it_replaced(self):
        self.quarantine()
        r = self.c.patch(self.url, {"file": SimpleUploadedFile("q1-clean.txt", b"clean minutes")}, format="multipart")
        self.assertEqual(r.status_code, 200, r.data)
        row = MeetingMinute.objects.get(pk=self.minute.pk)
        self.assertIsNone(row.quarantined_at)
        self.assertEqual((row.scan_status, row.scan_signature), ("unscanned", ""))
        served = self.c.get(f"{self.url}download/")
        self.assertEqual(served.status_code, 200)
        self.assertEqual(b"".join(served.streaming_content), b"clean minutes")


class RiskEditTests(APITestBase):
    def test_the_owner_and_a_manager_do_not_write_back_each_others_fields(self):
        risk = Risk.objects.create(title="Backups untested", owner=self.owner, likelihood=2, impact=2)

        def owner_moves_it_on(row):
            Risk.objects.filter(pk=row.pk).update(status=Risk.Status.MITIGATING, mitigation_plan="Restore test")

        with committed_after_read(RiskViewSet, owner_moves_it_on):
            r = self.client_for(self.manager).patch(f"/api/risks/{risk.pk}/", {"likelihood": 5}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        row = Risk.objects.get(pk=risk.pk)
        self.assertEqual((row.likelihood, row.status, row.mitigation_plan),
                         (5, Risk.Status.MITIGATING, "Restore test"))

    def test_closing_still_stamps_closed_at(self):
        risk = Risk.objects.create(title="Backups untested", owner=self.owner)
        r = self.client_for(self.owner).patch(f"/api/risks/{risk.pk}/", {"status": "closed"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIsNotNone(Risk.objects.get(pk=risk.pk).closed_at)
        r = self.client_for(self.owner).patch(f"/api/risks/{risk.pk}/", {"status": "open"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIsNone(Risk.objects.get(pk=risk.pk).closed_at)


class SnapshotQueriesTests(APITestBase):
    def start(self):
        with CaptureQueriesContext(connection) as seen:
            r = self.client_for(self.admin).post("/api/access-reviews/", {"name": "Q1"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data["id"], len(seen.captured_queries)

    def test_the_count_of_queries_does_not_grow_with_the_accounts(self):
        grant(self.tree.ctrl1, user=self.viewer)
        grant(self.tree.ctrl2, role=self.roles["Viewer"])
        grant(self.tree.cat, role=self.roles["Viewer"])
        self.start()  # once first, so anything read once per process is not counted against the second
        first, few = self.start()
        for i in range(6):
            make_user(f"extra{i}", self.roles["Viewer"])
        _, many = self.start()
        self.assertEqual(few, many)
        # And the counts are what they were: own grants plus the role's.
        row = AccessReviewItem.objects.get(review_id=first, username="val")
        self.assertEqual(row.folder_grants, 3)
        self.assertEqual(AccessReviewItem.objects.get(review_id=first, username="owen").folder_grants, 0)
        self.assertEqual(FolderPermission.objects.count(), 3)
        self.assertEqual(AccessReview.objects.count(), 3)


class RiskCloseTests(APITestBase):
    """Phase B fix round (B-K2): the status and closed_at are written together, so an edit that crossed a close or a
    reopen made meanwhile never leaves an open risk with a close date or a closed one without."""

    def consistent(self, risk):
        row = Risk.objects.get(pk=risk.pk)
        self.assertEqual(row.status == Risk.Status.CLOSED, row.closed_at is not None, (row.status, row.closed_at))
        return row

    def test_a_close_meanwhile_then_a_stale_mitigating(self):
        risk = Risk.objects.create(title="Backups untested", owner=self.owner)

        def closed(row):
            Risk.objects.filter(pk=row.pk).update(status=Risk.Status.CLOSED, closed_at=timezone.now())

        with committed_after_read(RiskViewSet, closed):
            r = self.client_for(self.owner).patch(f"/api/risks/{risk.pk}/", {"status": "mitigating"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.consistent(risk).status, Risk.Status.MITIGATING)

    def test_a_reopen_meanwhile_then_a_stale_closed(self):
        risk = Risk.objects.create(title="Backups untested", owner=self.owner, status=Risk.Status.CLOSED,
                                   closed_at=timezone.now())

        def reopened(row):
            Risk.objects.filter(pk=row.pk).update(status=Risk.Status.OPEN, closed_at=None)

        with committed_after_read(RiskViewSet, reopened):
            r = self.client_for(self.owner).patch(f"/api/risks/{risk.pk}/", {"status": "closed"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        # "closed" is what this request read, so it is no change: the reopen stands, and with it no close date.
        self.assertEqual(self.consistent(risk).status, Risk.Status.OPEN)

    def test_an_edit_of_a_risk_deleted_meanwhile_is_a_404(self):
        risk = Risk.objects.create(title="Backups untested", owner=self.owner)

        def deleted(row):
            Risk.objects.filter(pk=row.pk).delete()

        with committed_after_read(RiskViewSet, deleted):
            r = self.client_for(self.manager).patch(f"/api/risks/{risk.pk}/", {"likelihood": 4}, format="json")
        self.assertEqual(r.status_code, 404, getattr(r, "data", None))
        self.assertFalse(Risk.objects.filter(pk=risk.pk).exists())


class CompletionAsShownTests(APITestBase):
    """Phase B round 2 (B-K2): completing a review can name the decision the screen showed for each row. Any row whose
    decision changed since then is a 409 and nothing is revoked: a revocation nobody saw is never applied."""

    def setUp(self):
        super().setUp()
        self.c = self.client_for(self.admin)
        r = self.c.post("/api/access-reviews/", {"name": "Q1"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.review = AccessReview.objects.get(pk=r.data["id"])
        AccessReviewItem.objects.filter(review=self.review).update(decision="keep")
        self.row = AccessReviewItem.objects.get(review=self.review, username="val")

    def shown(self):
        return {str(pk): decision for pk, decision in
                AccessReviewItem.objects.filter(review=self.review).values_list("id", "decision")}

    def complete(self, body):
        return self.c.post(f"/api/access-reviews/{self.review.pk}/complete/", body, format="json")

    def test_a_decision_changed_since_the_screen_was_drawn_is_refused(self):
        seen = self.shown()
        AccessReviewItem.objects.filter(pk=self.row.pk).update(decision="revoke")    # another administrator
        r = self.complete({"decisions": seen})
        self.assertEqual(r.status_code, 409, r.data)
        self.assertEqual(r.data["code"], "decisions_changed")
        self.assertEqual(r.data["changed"], [{"id": self.row.pk, "username": "val", "decision": "revoke"}])
        self.review.refresh_from_db()
        self.assertEqual(self.review.status, AccessReview.Status.OPEN)
        self.viewer.refresh_from_db()
        self.assertTrue(self.viewer.is_active)

    def test_the_decisions_as_shown_are_applied(self):
        AccessReviewItem.objects.filter(pk=self.row.pk).update(decision="revoke")
        r = self.complete({"decisions": self.shown()})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["applied"]["revoked"], ["val"])
        self.viewer.refresh_from_db()
        self.assertFalse(self.viewer.is_active)

    def test_a_map_of_another_shape_is_a_400(self):
        seen = self.shown()
        partial = dict(list(seen.items())[1:])
        for bad in ([1, 2], "keep", {"x": "keep"}, {**seen, str(self.row.pk): "maybe"}, partial,
                    {**seen, "999999": "keep"}):
            with self.subTest(bad=str(bad)[:40]):
                r = self.complete({"decisions": bad})
                self.assertEqual(r.status_code, 400, r.data)
                self.assertIn("decisions", r.data)
        self.review.refresh_from_db()
        self.assertEqual(self.review.status, AccessReview.Status.OPEN)

    def test_a_completion_that_names_no_decisions_is_refused(self):
        """Cleanup pass: required (fail closed). The screen always sends them."""
        for body in ({}, {"decisions": None}):
            with self.subTest(body=body):
                r = self.complete(body)
                self.assertEqual(r.status_code, 400, r.data)
                self.assertEqual(str(r.data["decisions"]), "Send the decision shown for each row, by its id, so "
                                                          "the review is completed as you saw it.")
        self.review.refresh_from_db()
        self.assertEqual(self.review.status, AccessReview.Status.OPEN)


class SeriesAndGroupEditTests(APITestBase):
    """Phase B final gaps (B-K2): meeting series, champion groups and their members save only what an edit changes, so
    a cadence, owner, active flag or department set meanwhile is not written back by a stale edit."""

    def test_a_series_edit_keeps_a_cadence_owner_and_active_flag_set_meanwhile(self):
        series = MeetingSeries.objects.create(name="Security committee", required_per_year=4)

        def changed(row):
            MeetingSeries.objects.filter(pk=row.pk).update(required_per_year=12, owner=self.manager, active=False)

        with committed_after_read(MeetingSeriesViewSet, changed):
            r = self.client_for(self.manager).patch(f"/api/meeting-series/{series.pk}/",
                                                    {"description": "Monthly from Q2"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        row = MeetingSeries.objects.get(pk=series.pk)
        self.assertEqual((row.description, row.required_per_year, row.owner_id, row.active),
                         ("Monthly from Q2", 12, self.manager.pk, False))

    def test_a_group_edit_keeps_an_owner_set_meanwhile(self):
        from .models import ChampionGroup

        group = ChampionGroup.objects.create(name="Champions")

        def owned(row):
            ChampionGroup.objects.filter(pk=row.pk).update(owner=self.manager)

        with committed_after_read(ChampionGroupViewSet, owned):
            r = self.client_for(self.admin).patch(f"/api/champion-groups/{group.pk}/", {"purpose": "Phishing drills"},
                                                  format="json")
        self.assertEqual(r.status_code, 200, r.data)
        row = ChampionGroup.objects.get(pk=group.pk)
        self.assertEqual((row.purpose, row.owner_id), ("Phishing drills", self.manager.pk))

    def test_a_member_edit_keeps_a_department_set_meanwhile(self):
        from .models import ChampionGroup, GroupMember

        member = GroupMember.objects.create(group=ChampionGroup.objects.create(name="Champions"), user=self.owner,
                                            department="Sales")

        def moved(row):
            GroupMember.objects.filter(pk=row.pk).update(department="Finance")

        with committed_after_read(GroupMemberViewSet, moved):
            r = self.client_for(self.admin).patch(f"/api/group-members/{member.pk}/", {"note": "Back in March"},
                                                  format="json")
        self.assertEqual(r.status_code, 200, r.data)
        row = GroupMember.objects.get(pk=member.pk)
        self.assertEqual((row.note, row.department), ("Back in March", "Finance"))
