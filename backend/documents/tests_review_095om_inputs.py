"""Phase B review (B-K2) of the 0.9.5om round: a value of the wrong type in a request is a 400, never a 500."""
from testutils import APITestBase, make_doc

from .models import Document


class RenameInputTests(APITestBase):
    def test_a_name_that_is_not_text_is_refused(self):
        doc = make_doc(self.tree.ctrl1, self.owner, name="Access policy")
        c = self.client_for(self.manager)
        for bad in (5, ["Policy"], {"x": "y"}, True, None, "   "):
            with self.subTest(bad=bad):
                r = c.post(f"/api/documents/{doc.pk}/rename/", {"name": bad}, format="json")
                self.assertEqual(r.status_code, 400, getattr(r, "data", None))
                self.assertEqual(str(r.data["name"]), "A new name is required.")
        self.assertEqual(Document.objects.get(pk=doc.pk).name, "Access policy")
        r = c.post(f"/api/documents/{doc.pk}/rename/", {"name": "  Access policy v2 "}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(Document.objects.get(pk=doc.pk).name, "Access policy v2")
