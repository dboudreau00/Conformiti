"""Phase B review (B-K2) of the 0.9.5om round: a value of the wrong type in a request is a 400, never a 500."""
from django.test import override_settings

from testutils import APITestBase

from .models import QuestionnaireInvite, Vendor


@override_settings(PUBLIC_URL="https://grc.example.test")
class SendInputTests(APITestBase):
    def test_an_address_that_is_not_text_is_refused(self):
        vendor = Vendor.objects.create(name="Cloudy", tier="high")
        c = self.client_for(self.manager)
        url = f"/api/vendors/{vendor.pk}/questionnaire/send/"
        for bad in (5, ["rae@cloudy.example"], {"to": "rae@cloudy.example"}, True):
            with self.subTest(bad=bad):
                r = c.post(url, {"email": bad}, format="json")
                self.assertEqual(r.status_code, 400, getattr(r, "data", None))
                self.assertIn("email", r.data)
        self.assertFalse(QuestionnaireInvite.objects.exists())
        r = c.post(url, {"email": " rae@cloudy.example "}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(QuestionnaireInvite.objects.get().sent_to, "rae@cloudy.example")
