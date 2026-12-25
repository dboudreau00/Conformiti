"""0.9.5ol audit, audit trail: the field list of a write names what the record took, not what the caller typed."""
from audit.models import AuditLog
from documents.models import Folder
from testutils import APITestBase


class FieldListTests(APITestBase):
    def last(self):
        return AuditLog.objects.order_by("-pk").first().detail

    def test_junk_names_cannot_push_the_real_fields_out_or_put_words_in_the_trail(self):
        shelf = Folder.objects.create(name="Shelf")
        body = {f"approved_by_the_ciso_{i:02d}_{'z' * 30}": 1 for i in range(8)}
        body.update({"name": "Sub", "parent": shelf.pk, "owner": self.owner.pk})
        r = self.client_for(self.manager).post("/api/folders/", body, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        detail = self.last()
        for name in ("name", "parent", "owner"):
            self.assertIn(name, detail)
        self.assertNotIn("ciso", detail)
        self.assertIn("8 other names sent and ignored", detail)

    def test_a_plain_write_reads_as_before(self):
        r = self.client_for(self.manager).post("/api/folders/", {"name": "Plain"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(self.last().endswith(", set name"), self.last())


class UnnamedRouteTests(APITestBase):
    """A write to a route this module has no name for keeps the names it was sent: such a route may read its body by
    hand, behind a serializer that declares none of them."""

    def test_the_field_list_is_only_cut_for_a_record_the_trail_knows(self):
        from unittest import mock

        from audit import middleware

        self.assertEqual(middleware._phrase("create", ["api", "somewhere-else"], ""), None)
        with mock.patch.object(middleware, "_recognised", side_effect=AssertionError("not for an unnamed route")):
            with mock.patch.object(middleware, "_phrase", return_value=None):
                r = self.client_for(self.manager).post("/api/folders/", {"name": "Kept", "extra_key": 1}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        detail = AuditLog.objects.order_by("-pk").first().detail
        self.assertIn("fields=name,extra_key", detail)
