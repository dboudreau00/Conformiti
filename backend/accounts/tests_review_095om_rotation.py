"""0.9.5om review, phase B: ``rotate_field_keys`` never writes an old secret over a new one.

The command read every row of a table, then re-encrypted and saved them one by one. A secret set in between (an
administrator replacing the Jira token or a webhook, a person setting up their authenticator again) was overwritten
with the old one under the new key, and the change was lost. Each row is now written only while it still holds what
was read; a row changed since is already under the newest key."""
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings

from config import fieldcrypto
from integrations.models import JiraIntegration

KEY_A = "rotation-review-key-one-aaaaaaaaaaaaaaaaaaaaaa"
KEY_B = "rotation-review-key-two-bbbbbbbbbbbbbbbbbbbbbb"


def raw_token(pk):
    return JiraIntegration.objects.filter(pk=pk).values_list("api_token", flat=True).first()


class RotationRaceTests(TestCase):
    def setUp(self):
        with override_settings(FIELD_ENCRYPTION_KEYS=[KEY_A]):
            self.jira = JiraIntegration.get_solo()
            self.jira.api_token = "old-token"
            self.jira.save(update_fields=["api_token"])

    def test_a_secret_set_after_the_read_is_kept(self):
        aad = fieldcrypto.aad_for(JiraIntegration._meta.db_table, "api_token", self.jira.pk)
        with override_settings(FIELD_ENCRYPTION_KEYS=[KEY_B, KEY_A]):
            replaced = fieldcrypto.encrypt("new-token", aad)
            original = fieldcrypto.decrypt

            def replaced_meanwhile(envelope, data):
                # Another request sets the new token once the command has read the row.
                if data == aad:
                    JiraIntegration.objects.filter(pk=self.jira.pk).update(api_token=replaced)
                return original(envelope, data)

            with mock.patch.object(fieldcrypto, "decrypt", replaced_meanwhile):
                out = StringIO()
                call_command("rotate_field_keys", stdout=out, stderr=StringIO())
            self.assertEqual(raw_token(self.jira.pk), replaced)
            self.assertEqual(JiraIntegration.get_solo().api_token, "new-token")
            self.assertIn("integrations_jiraintegration.api_token", out.getvalue())

    def test_an_unchanged_row_is_still_moved_onto_the_newest_key(self):
        with override_settings(FIELD_ENCRYPTION_KEYS=[KEY_B, KEY_A]):
            out = StringIO()
            call_command("rotate_field_keys", stdout=out, stderr=StringIO())
            newest = fieldcrypto.key_ids()[0]
            self.assertEqual(fieldcrypto.envelope_key_id(raw_token(self.jira.pk)), newest)
        with override_settings(FIELD_ENCRYPTION_KEYS=[KEY_B]):
            self.assertEqual(JiraIntegration.get_solo().api_token, "old-token")
