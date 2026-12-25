"""0.9.5ol audit, governance: a spreadsheet the importer cannot read is a message, never a server error."""
import io
import zipfile

from governance.risk_import import normalize, parse_upload
from testutils import APITestBase, make_xlsx


class UnreadableImportTests(APITestBase):
    def test_a_cell_of_hundreds_of_digits_is_reported_not_raised(self):
        digits = "9" * 400
        rows = parse_upload("r.csv", f"Title,Likelihood,Impact,Due date\nBackups,{digits},{digits},{digits}\n".encode())
        records, issues, fatal = normalize(rows)
        self.assertFalse(fatal)
        self.assertTrue(issues)

    def test_a_member_that_does_not_inflate_is_a_clean_refusal(self):
        good = make_xlsx([["Title"], ["Backups"]])
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(good)) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
            for item in src.infolist():
                dst.writestr(item.filename, src.read(item.filename))
        raw = bytearray(out.getvalue())
        with zipfile.ZipFile(io.BytesIO(bytes(raw))) as zf:
            info = zf.getinfo("xl/worksheets/sheet1.xml")
            start = info.header_offset + 30 + len(info.filename.encode()) + len(info.extra)
        for i in range(start, start + min(info.compress_size, 12)):
            raw[i] = 0xFF
        with self.assertRaises(ValueError):
            parse_upload("r.xlsx", bytes(raw))


from django.core.files.base import ContentFile  # noqa: E402

from documents import monitor  # noqa: E402
from documents.tests_monitor import ClamdMixin  # noqa: E402
from governance.models import MeetingMinute, MeetingSeries  # noqa: E402

BAD = b"test-malware-marker"


class MinutesAreRescannedTests(ClamdMixin, APITestBase):
    """A file attached to meeting minutes is one the product serves: the sweep opens it and a match quarantines it."""

    def setUp(self):
        super().setUp()
        self.clamd.forced = None
        # The marker, not a real EICAR file: desktop antivirus deletes those from the temp folder mid-run.
        self.clamd.reply_for = lambda payload: (
            b"stream: Test.Marker FOUND\0" if BAD in payload else b"stream: OK\0")
        self.addCleanup(self.clamd.__dict__.pop, "reply_for", None)
        series = MeetingSeries.objects.create(name="Security council", required_per_year=4, owner=self.manager)
        self.minute = MeetingMinute.objects.create(
            series=series, date="2026-11-03", title="November council", created_by=self.manager,
            file=ContentFile(BAD, name="minutes.bin"))
        self.c = self.client_for(self.manager)
        self.url = f"/api/meeting-minutes/{self.minute.pk}/download/"

    def test_a_file_the_scanner_later_matches_is_quarantined_and_refused(self):
        self.assertEqual(self.c.get(self.url).status_code, 200)
        with self.scanning():
            counts = monitor.rescan(MeetingMinute.objects.all())
        self.assertEqual(counts["infected"], 1)
        self.minute.refresh_from_db()
        self.assertIsNotNone(self.minute.quarantined_at)
        refused = self.c.get(self.url)
        self.assertEqual(refused.status_code, 403)
        self.assertIn("quarantined", str(refused.data["detail"]))

    def test_the_command_sweeps_minutes_too(self):
        from io import StringIO

        from django.core.management import call_command
        from django.core.management.base import CommandError

        with self.scanning(), self.assertRaises(CommandError):
            call_command("scan_evidence", "--all", stdout=StringIO())
        self.minute.refresh_from_db()
        self.assertEqual(self.minute.scan_status, "infected")
