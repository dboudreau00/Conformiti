"""0.9.5ol audit, documents: naming a folder's owner takes manage, on create as on update."""
from documents.models import Folder
from testutils import APITestBase, grant, make_doc


class FolderOwnerOnCreateTests(APITestBase):
    def setUp(self):
        super().setUp()
        self.hr = Folder.objects.create(name="HR")
        self.doc = make_doc(self.hr, self.manager, name="Handbook")

    def _create(self, user, **body):
        return self.client_for(user).post("/api/folders/", {"name": "Sub", "parent": self.hr.pk, **body},
                                          format="json")

    def test_edit_alone_cannot_name_an_owner(self):
        grant(self.hr, user=self.viewer, level="edit")
        for owner in (self.viewer.pk, self.owner.pk):
            with self.subTest(owner=owner):
                r = self._create(self.viewer, owner=owner)
                self.assertEqual(r.status_code, 403, r.data)
        self.assertFalse(Folder.objects.filter(parent=self.hr).exists())

    def test_edit_alone_still_creates_an_unowned_folder(self):
        grant(self.hr, user=self.viewer, level="edit")
        r = self._create(self.viewer)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIsNone(r.data["owner"])
        self.assertEqual(r.data["my_access"], "edit")
        self.assertEqual(self._create(self.viewer, name="Other", owner=None).status_code, 201)

    def test_manage_on_the_parent_may_name_an_owner(self):
        grant(self.hr, user=self.viewer, level="manage")
        r = self._create(self.viewer, owner=self.owner.pk)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["owner"], self.owner.pk)

    def test_a_folder_manager_may_name_an_owner(self):
        r = self._create(self.manager, owner=self.owner.pk)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["owner"], self.owner.pk)


def _stored_as(folder, owner, title, filename, content):
    """A document whose title and stored file name differ, as an upload titled by hand does."""
    from django.core.files.base import ContentFile

    from documents.models import Document

    doc = Document(folder=folder, name=title, owner=owner, created_by=owner, review_cadence="annual",
                   status=Document.Status.APPROVED)
    doc.file.save(filename, ContentFile(content), save=False)
    doc.save()
    return doc


class PreviewKindTests(APITestBase):
    """The preview reads the type from the stored file when the title does not end in one."""

    def _preview(self, doc):
        c = self.client_for(self.manager)
        c.raise_request_exception = False
        return c.get(f"/api/documents/{doc.pk}/preview/")

    def test_a_title_with_a_version_number_still_previews(self):
        from documents.tests import _docx, _xlsx_simple

        cases = [("Access Policy v1.2", "access-policy.docx", _docx([("", "Body")]), "docx"),
                 ("Q3 Rev. B", "q3.xlsx", _xlsx_simple([["a", "b"]]), "xlsx"),
                 ("Notes 2026.12", "notes.txt", b"plain words", "text")]
        for title, filename, content, kind in cases:
            with self.subTest(title=title):
                r = self._preview(_stored_as(self.tree.ctrl1, self.owner, title, filename, content))
                self.assertEqual(r.status_code, 200, r.data)
                self.assertEqual(r.data["kind"], kind)

    def test_a_sheet_target_written_from_the_package_root_is_read(self):
        from documents.tests import _xlsx_simple
        import io
        import zipfile

        plain = _xlsx_simple([["Control", "Owner"], ["TC1.1", "Owen"]])
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(plain)) as src, zipfile.ZipFile(out, "w") as dst:
            for item in src.infolist():
                data = src.read(item.filename)
                if item.filename == "xl/_rels/workbook.xml.rels":
                    data = data.replace(b'Target="worksheets/sheet1.xml"', b'Target="/xl/worksheets/sheet1.xml"')
                    self.assertIn(b'Target="/xl/', data)
                dst.writestr(item.filename, data)
        r = self._preview(_stored_as(self.tree.ctrl1, self.owner, "Register", "register.xlsx", out.getvalue()))
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["sheets"][0]["rows"], [["Control", "Owner"], ["TC1.1", "Owen"]])

    def test_a_file_not_laid_out_as_its_type_says_has_no_preview_and_is_not_a_server_error(self):
        from documents.tests import _docx, _xlsx_simple

        long_cell = b'a,"' + b"x" * 140000 + b'"\n'
        bad_level = _rezip(_docx([("list", "Point")]), "word/document.xml", b'w:ilvl w:val="0"', b'w:ilvl w:val="x"')
        empty_shared = _rezip(_xlsx_simple([["a"]]), "xl/worksheets/sheet1.xml",
                              b'<c r="A1" t="inlineStr"><is><t>a</t></is></c>', b'<c r="A1" t="s"><v/></c>')
        cases = [("list", "list.csv", long_cell), ("levels", "levels.docx", bad_level),
                 ("shared", "shared.xlsx", empty_shared)]
        for title, filename, content in cases:
            with self.subTest(file=filename):
                r = self._preview(_stored_as(self.tree.ctrl1, self.owner, title, filename, content))
                self.assertEqual(r.status_code, 415, getattr(r, "data", r.content[:200]))


def _rezip(data, member, old, new):
    import io
    import zipfile

    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w") as dst:
        for item in src.infolist():
            part = src.read(item.filename)
            if item.filename == member:
                assert old in part, (member, part[:200])
                part = part.replace(old, new)
            dst.writestr(item.filename, part)
    return out.getvalue()


class ReviewClockOnEditTests(APITestBase):
    """An edit that does not touch the cadence or the last review leaves the review date and the reminders alone."""

    def setUp(self):
        super().setUp()
        from django.utils import timezone

        self.due = timezone.localdate() + timezone.timedelta(days=12)
        self.doc = make_doc(self.tree.ctrl1, owner=self.owner, name="Policy", days=12)
        self.assertIsNone(self.doc.last_reviewed)
        type(self.doc).objects.filter(pk=self.doc.pk).update(reminders_sent=[30])
        self.c = self.client_for(self.manager)

    def test_a_description_edit_on_a_never_reviewed_document_moves_nothing(self):
        r = self.c.patch(f"/api/documents/{self.doc.pk}/", {"description": "typo fixed"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.doc.refresh_from_db()
        self.assertEqual(self.doc.next_review_date, self.due)
        self.assertEqual(self.doc.reminders_sent, [30])

    def test_a_cadence_change_still_recomputes_and_clears_the_reminders(self):
        r = self.c.patch(f"/api/documents/{self.doc.pk}/", {"review_cadence": "quarterly"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.doc.refresh_from_db()
        self.assertNotEqual(self.doc.next_review_date, self.due)
        self.assertEqual(self.doc.reminders_sent, [])


class RunnableUploadTests(APITestBase):
    def test_more_types_windows_runs_on_a_double_click_are_refused_by_name(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from rest_framework.exceptions import ValidationError as Refused
        from django.core.exceptions import ValidationError as DjangoRefused

        from documents.uploads import validate_upload

        for name in ("addin.xll", "deck.ppam", "run.wsf", "open.lnk", "panel.cpl", "keys.reg", "disk.iso"):
            with self.subTest(name=name):
                with self.assertRaises((Refused, DjangoRefused)):
                    validate_upload(SimpleUploadedFile(name, b"harmless bytes"))


class HiddenIsMissingTests(APITestBase):
    """An id the caller may not see answers exactly as one that is not there: on list filters and on the writes that
    take a document id."""

    def setUp(self):
        super().setUp()
        self.secret = Folder.objects.create(name="Investigations")
        self.hidden = make_doc(self.secret, self.manager, name="Whistleblower notes")
        self.open_folder = Folder.objects.create(name="Shared")
        grant(self.open_folder, user=self.owner, level="edit")
        grant(self.tree.ctrl1, user=self.owner, level="edit")
        self.c = self.client_for(self.owner)

    def test_list_filters_answer_a_hidden_id_and_a_missing_id_alike(self):
        for url in ("/api/documents/?folder={}", "/api/folders/?parent={}", "/api/control-evidence/?document={}"):
            real = self.hidden.pk if "document" in url else self.secret.pk
            with self.subTest(url=url):
                seen, missing = self.c.get(url.format(real)), self.c.get(url.format(999999))
                self.assertEqual((seen.status_code, missing.status_code), (200, 200))
                self.assertEqual(seen.data["count"], 0)
                self.assertEqual(missing.data["count"], 0)

    def test_a_filter_still_filters_what_the_caller_can_see(self):
        mine = make_doc(self.open_folder, self.owner, name="Mine")
        r = self.c.get(f"/api/documents/?folder={self.open_folder.pk}")
        self.assertEqual([d["id"] for d in r.data["results"]], [mine.pk])
        self.assertEqual(self.c.get("/api/documents/?folder=abc").status_code, 400)

    def test_linking_evidence_answers_a_hidden_document_as_missing_even_when_it_is_already_linked(self):
        from compliance.models import ControlEvidence
        from testutils import assert_same_as_missing

        ControlEvidence.objects.create(control=self.tree.c1, document=self.hidden, linked_by=self.manager)
        for control in (self.tree.c1, self.tree.c2):
            with self.subTest(control=control.control_id):
                real = self.c.post("/api/control-evidence/", {"control": control.pk, "document": self.hidden.pk},
                                   format="json")
                missing = self.c.post("/api/control-evidence/", {"control": control.pk, "document": 999999},
                                      format="json")
                assert_same_as_missing(self, real, missing, self.hidden.pk)

    def test_a_calendar_event_cannot_be_pointed_at_a_hidden_document(self):
        from accounts.models import Role
        from testutils import assert_same_as_missing, make_user

        scheduler = make_user("sched", Role.objects.create(name="Scheduler", can_manage_documents=True))
        body = {"title": "Review", "date": "2027-01-10"}
        made = self.client_for(self.manager).post("/api/calendar/", {**body, "document": self.hidden.pk}, format="json")
        self.assertEqual(made.status_code, 201, made.data)
        limited = self.client_for(scheduler)
        real = limited.post("/api/calendar/", {**body, "document": self.hidden.pk}, format="json")
        missing = limited.post("/api/calendar/", {**body, "document": 999999}, format="json")
        assert_same_as_missing(self, real, missing, self.hidden.pk)
        # Saving back an event that already links a document the editor cannot see keeps the link.
        kept = limited.patch(f"/api/calendar/{made.data['id']}/", {"title": "Review, moved"}, format="json")
        self.assertEqual(kept.status_code, 200, kept.data)
        again = limited.patch(f"/api/calendar/{made.data['id']}/", {"document": self.hidden.pk}, format="json")
        self.assertEqual(again.status_code, 200, again.data)


class RenamedMacroPartTests(APITestBase):
    def _package(self, content_types, parts):
        import io
        import zipfile

        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as zf:
            zf.writestr("[Content_Types].xml", content_types)
            for name, data in parts.items():
                zf.writestr(name, data)
        return out.getvalue()

    def test_a_vba_project_under_another_name_is_refused_by_what_the_package_declares(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from rest_framework.exceptions import ValidationError as Refused

        from documents.uploads import validate_upload

        declared = ('<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                    '<Override PartName="/ppt/x.bin" ContentType="application/vnd.ms-office.vbaProject"/></Types>')
        data = self._package(declared, {"ppt/x.bin": b"renamed vba", "ppt/presentation.xml": b"<p/>"})
        for name in ("deck.pptx", "bundle.zip", "report.docx"):
            with self.subTest(name=name):
                with self.assertRaises(Refused):
                    validate_upload(SimpleUploadedFile(name, data))

    def test_an_ordinary_office_file_is_still_accepted(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from documents.tests import _docx
        from documents.uploads import validate_upload

        upload = SimpleUploadedFile("policy.docx", _docx([("", "Body")]))
        self.assertIs(validate_upload(upload), upload)
