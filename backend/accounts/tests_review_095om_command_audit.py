"""0.9.5om review, phase B gap fixes: the management commands write their audit entries through
audit.events.write_entry, the one rule for an audit row (its own savepoint), like every other writer."""
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import TestCase

from audit import events
from audit.models import AuditLog
from testutils import make_user


class CommandAuditTests(TestCase):
    def test_link_oidc_identity_writes_through_the_one_rule(self):
        make_user("pat")
        with mock.patch("accounts.management.commands.link_oidc_identity.write_entry",
                        wraps=events.write_entry) as written:
            call_command("link_oidc_identity", "pat", "subject-1", "--issuer", "https://idp.example",
                         stdout=StringIO())
            call_command("link_oidc_identity", "pat", "--unlink", stdout=StringIO())
        self.assertEqual(written.call_count, 2)
        self.assertEqual(AuditLog.objects.filter(object_type="auth").count(), 2)

    def test_remove_demo_data_writes_its_record_through_the_one_rule(self):
        with mock.patch.object(events, "write_entry", wraps=events.write_entry) as written:
            call_command("remove_demo_data", stdout=StringIO())
        self.assertEqual([c.kwargs["object_type"] for c in written.call_args_list], ["demo-data"])
