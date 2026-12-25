"""CSV and XLSX parsing for the risk register: standard library only, and Django-free on purpose so it tests
standalone. Bytes in; normalized row dicts and per-row issues out. The view resolves owners and controls."""
import csv
import io
import posixpath
import re
import zipfile
import zlib
import xml.etree.ElementTree as ET
from datetime import date, timedelta

from documents.ooxml import XmlRefused, safe_fromstring, unescape_xstring

MAX_FILE_BYTES = 2 * 1024 * 1024        # request-level guard (2 MB)
MAX_UNZIPPED_BYTES = 20 * 1024 * 1024   # zip-bomb guard for xlsx
MAX_ROWS = 1000
MAX_TEXT = 20000

FIELDS = [
    "title", "description", "status", "risk_type", "treatment",
    "likelihood", "impact", "owner", "control",
    "due_date", "identified_on", "jira_key", "mitigation_plan", "note",
]

HEADER_ALIASES = {
    "title": "title", "risk": "title", "risk title": "title", "name": "title",
    "description": "description", "details": "description", "summary": "description",
    "status": "status", "state": "status",
    "type": "risk_type", "risk type": "risk_type", "category": "risk_type", "source": "risk_type",
    "treatment": "treatment", "response": "treatment", "risk response": "treatment",
    "likelihood": "likelihood", "probability": "likelihood",
    "impact": "impact", "severity": "impact",
    "owner": "owner", "assigned to": "owner", "assignee": "owner", "risk owner": "owner",
    "control": "control", "control id": "control", "related control": "control",
    "due": "due_date", "due date": "due_date", "target date": "due_date",
    "remediation due": "due_date",
    "identified": "identified_on", "identified on": "identified_on",
    "date identified": "identified_on", "raised": "identified_on",
    "jira": "jira_key", "jira key": "jira_key", "ticket": "jira_key", "issue": "jira_key",
    "mitigation": "mitigation_plan", "mitigation plan": "mitigation_plan",
    "plan": "mitigation_plan", "remediation": "mitigation_plan",
    "remediation plan": "mitigation_plan",
    "note": "note", "notes": "note", "comment": "note", "comments": "note",
}

SCALE_WORDS = {
    "very low": 1, "rare": 1, "minimal": 1,
    "low": 2, "unlikely": 2, "minor": 2,
    "medium": 3, "moderate": 3, "possible": 3,
    "high": 4, "likely": 4, "major": 4,
    "very high": 5, "almost certain": 5, "critical": 5, "severe": 5,
}

STATUS_ALIASES = {
    "open": "open", "new": "open", "identified": "open",
    "in progress": "mitigating", "in-progress": "mitigating",
    "mitigating": "mitigating", "remediating": "mitigating",
    "in remediation": "mitigating",
    "accepted": "accepted", "risk accepted": "accepted",
    "closed": "closed", "done": "closed", "resolved": "closed",
    "complete": "closed", "completed": "closed",
}

TYPE_ALIASES = {
    "control gap": "control_gap", "control_gap": "control_gap", "gap": "control_gap",
    "audit finding": "audit_finding", "audit_finding": "audit_finding",
    "finding": "audit_finding", "audit": "audit_finding",
    "pentest": "pentest", "pen test": "pentest", "penetration test": "pentest",
    "vendor": "vendor", "third party": "vendor", "third-party": "vendor",
    "supplier": "vendor",
    "incident": "incident",
    "other": "other",
}

TREATMENT_ALIASES = {
    "mitigate": "mitigate", "reduce": "mitigate", "remediate": "mitigate",
    "accept": "accept", "tolerate": "accept",
    "transfer": "transfer", "share": "transfer",
    "avoid": "avoid", "terminate": "avoid",
}

_XLSX_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


class Rows(list):
    """Parsed rows, plus the encoding a CSV was decoded with so the view can say when it was not UTF-8."""

    encoding = "utf-8"


def _decode_csv(data):
    """UTF-8 first, then Windows-1252 (what Excel's plain "CSV" writes). Never substitutes characters: a file that
    is neither is refused."""
    try:
        return data.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp1252"), "windows-1252"
    except UnicodeDecodeError:
        raise ValueError("The CSV file is not UTF-8 or Windows-1252 text. Save it as CSV UTF-8 and import it again.")


def _read_csv(data):
    text, encoding = _decode_csv(data)
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    # csv.Error (an oversized cell, say) is not a ValueError: it is converted below so the view answers 400, not 500.
    rows = Rows()
    rows.encoding = encoding
    try:
        for row in csv.reader(io.StringIO(text), dialect):
            rows.append([(cell or "").strip() for cell in row])
            if len(rows) > MAX_ROWS + 1:
                break
    except csv.Error as exc:
        raise ValueError(f"Could not parse the CSV file: {exc}")
    return rows


# The row builder allocates one slot per column, so an unbounded column index is an allocation primitive. No register
# has this many columns (Excel's own limit is 16384).
MAX_COLS = 512


def _bounded_read(zf, name):
    """Read one archive member with a hard ceiling on decompressed size: ``read(n)`` passes n to the decompressor as
    max_length, so nothing larger is allocated, unlike ``zf.read(name)``, which expands whatever the archive holds."""
    with zf.open(name) as fh:
        raw = fh.read(MAX_UNZIPPED_BYTES + 1)
    if len(raw) > MAX_UNZIPPED_BYTES:
        raise ValueError("Spreadsheet is too large to import.")
    return raw


def _col_index(ref):
    """'B7' -> 1 (zero-based column index from a cell reference)."""
    letters = "".join(ch for ch in ref if ch.isalpha()).upper()[:3]
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - 64)
    return max(idx - 1, 0)


def _cell_text(cell, shared):
    t = cell.get("t", "")
    if t == "s":  # shared string
        v = cell.find(f"{_XLSX_NS}v")
        try:
            return shared[int(v.text)] if v is not None and v.text is not None else ""
        except (ValueError, IndexError):
            return ""
    if t == "inlineStr":
        return unescape_xstring("".join(node.text or "" for node in cell.iter(f"{_XLSX_NS}t")))
    if t == "b":
        v = cell.find(f"{_XLSX_NS}v")
        return "TRUE" if v is not None and v.text == "1" else "FALSE"
    v = cell.find(f"{_XLSX_NS}v")  # numbers, dates-as-serials, formula results
    text = (v.text or "").strip() if v is not None and v.text else ""
    # A formula that returns text carries it in <v> with the same escapes.
    return unescape_xstring(text) if t == "str" else text


_REL_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PKG_REL_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def _sheet_number(name):
    return int(re.search(r"(\d+)\.xml$", name).group(1))


def _first_sheet_member(zf):
    """The archive member of the workbook's first sheet, in the order xl/workbook.xml lists them. A package with no
    usable workbook part falls back to the lowest-numbered sheet file."""
    names = set(zf.namelist())
    if "xl/workbook.xml" in names and "xl/_rels/workbook.xml.rels" in names:
        workbook = safe_fromstring(_bounded_read(zf, "xl/workbook.xml"))
        first = next(workbook.iter(f"{_XLSX_NS}sheet"), None)
        rid = first.get(f"{_REL_NS}id") if first is not None else None
        if rid:
            rels = safe_fromstring(_bounded_read(zf, "xl/_rels/workbook.xml.rels"))
            for rel in rels.iter(f"{_PKG_REL_NS}Relationship"):
                if rel.get("Id") == rid:
                    target = rel.get("Target") or ""
                    member = target[1:] if target.startswith("/") else posixpath.normpath(f"xl/{target}")
                    return member if member in names else None
    sheets = [n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)]
    return min(sheets, key=_sheet_number) if sheets else None


def _read_xlsx(data):
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("Not a valid .xlsx file.")
    # A cheap early-out only: file_size is what the archive claims. The real ceiling is _bounded_read's, per member.
    if sum(i.file_size for i in zf.infolist()) > MAX_UNZIPPED_BYTES:
        raise ValueError("Spreadsheet is too large to import.")

    # ET.ParseError is a SyntaxError, not a ValueError: it is converted below so the view answers 400, not 500.
    try:
        sheet_member = _first_sheet_member(zf)
        if sheet_member is None:
            raise ValueError("No worksheet found in the .xlsx file.")
        shared = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root = safe_fromstring(_bounded_read(zf, "xl/sharedStrings.xml"))
            for si in root.iter(f"{_XLSX_NS}si"):
                shared.append(unescape_xstring("".join(node.text or "" for node in si.iter(f"{_XLSX_NS}t"))))

        root = safe_fromstring(_bounded_read(zf, sheet_member))
    except (ET.ParseError, XmlRefused):
        # XmlRefused: a DOCTYPE, which a spreadsheet never needs and an entity-expansion attack depends on.
        raise ValueError("The .xlsx file is corrupt or unreadable.")
    except (zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError):
        # A member that does not inflate, is encrypted, or is packed in a way zipfile does not read.
        raise ValueError("The .xlsx file is corrupt or unreadable.")
    rows = []
    for row_el in root.iter(f"{_XLSX_NS}row"):
        cells = {}
        fallback = 0
        for cell in row_el.findall(f"{_XLSX_NS}c"):
            ref = cell.get("r")
            idx = _col_index(ref) if ref else fallback
            fallback = idx + 1
            if idx >= MAX_COLS:
                continue
            cells[idx] = _cell_text(cell, shared).strip()
        if cells:
            width = max(cells) + 1
            rows.append([cells.get(i, "") for i in range(width)])
        else:
            rows.append([])
        if len(rows) > MAX_ROWS + 1:
            break
    return rows


def parse_upload(filename, data):
    """Rows by file extension; raises ValueError with a message that is safe to show the user."""
    name = (filename or "").lower()
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("File is larger than the 2 MB import limit.")
    if name.endswith(".csv") or name.endswith(".txt"):
        return _read_csv(data)
    if name.endswith(".xlsx"):
        return _read_xlsx(data)
    raise ValueError("Unsupported file type: upload a .csv or .xlsx file.")


def _norm_header(h):
    return re.sub(r"\s+", " ", (h or "").strip().strip("*").lower())


def map_headers(header_row):
    """A canonical field (or None) per column; unknown columns are ignored so existing registers import unchanged."""
    return [HEADER_ALIASES.get(_norm_header(h)) for h in header_row]


def _label(field):
    """A field name as a person says it: "risk_type" is "Risk type"."""
    return field.replace("_", " ").capitalize()


def _norm_scale(value, field, row_n, issues):
    v = (value or "").strip().lower()
    if not v:
        return None
    # Bounded: a cell of hundreds of digits is a float too large to turn into an integer.
    if re.fullmatch(r"\d{1,9}(\.0{1,9})?", v):
        n = int(float(v))
        if 1 <= n <= 5:
            return n
        issues.append({"row": row_n, "field": field,
                       "message": f"{_label(field)} must be between 1 and 5, not \"{value}\""})
        return None
    if v in SCALE_WORDS:
        return SCALE_WORDS[v]
    issues.append({"row": row_n, "field": field,
                   "message": f"Unrecognised {_label(field).lower()} \"{value}\" (use 1 to 5, or low, medium or high)"})
    return None


def _norm_choice(value, aliases, field, row_n, issues, default=None):
    v = re.sub(r"\s+", " ", (value or "").strip().lower())
    if not v:
        return default
    if v in aliases:
        return aliases[v]
    issues.append({"row": row_n, "field": field,
                   "message": f"Unrecognised {_label(field).lower()} \"{value}\", using the default"})
    return default


def _excel_serial_to_date(n):
    # Excel counts a fictitious 1900-02-29, so the epoch is 1899-12-30. Plausible range only (1955-2079).
    if not (20000 <= n <= 65700):
        return None
    return date(1899, 12, 30) + timedelta(days=int(n))


def _norm_date(value, field, row_n, issues):
    v = (value or "").strip()
    if not v:
        return None
    # A date-time cell carries a fractional serial (45658.5 is midday): the integer day is the date.
    if re.fullmatch(r"\d{1,9}(\.\d{1,12})?", v):
        d = _excel_serial_to_date(int(float(v)))
        if d:
            return d
    for fmt in (None, "%m/%d/%Y", "%d/%m/%Y", "%Y/%m/%d", "%d %b %Y", "%b %d, %Y"):
        try:
            if fmt is None:
                return date.fromisoformat(v[:10])
            from datetime import datetime as _dt
            parsed = _dt.strptime(v, fmt).date()
        except ValueError:
            continue
        if fmt == "%m/%d/%Y":
            # Month first is kept for compatibility, but a string that is also a real day/month date is not guessed
            # in silence.
            try:
                other = _dt.strptime(v, "%d/%m/%Y").date()
            except ValueError:
                other = parsed
            if other != parsed:
                issues.append({"row": row_n, "field": field,
                               "message": f"Date \"{value}\" is read as month/day; use YYYY-MM-DD to be sure"})
        return parsed
    issues.append({"row": row_n, "field": field,
                   "message": f"Could not read date \"{value}\" (use YYYY-MM-DD)"})
    return None


def normalize(rows):
    """``rows`` are raw string rows, header first. Returns ``(records, issues, error)``: canonical dicts tagged with
    their 1-based file row, non-fatal row-tagged warnings, and a fatal message (no header, no Title column) or None."""
    issues = []
    if not rows:
        return [], [], "The file is empty."
    header = map_headers(rows[0])
    if "title" not in header:
        return [], [], ("Could not find a Title column. Recognised headers include: "
                        "Title, Description, Status, Type, Likelihood, Impact, Owner, "
                        "Control, Due date, Jira, Mitigation plan, Note.")

    records = []
    for offset, raw in enumerate(rows[1:], start=2):
        if len(records) >= MAX_ROWS:
            issues.append({"row": offset, "field": "",
                           "message": f"Stopped at the {MAX_ROWS}-row import limit."})
            break
        if not any((c or "").strip() for c in raw):
            continue
        rec = {f: "" for f in FIELDS}
        for i, field in enumerate(header):
            if field and i < len(raw):
                rec[field] = (raw[i] or "").strip()

        title = rec["title"][:255].strip()
        if not title:
            issues.append({"row": offset, "field": "title",
                           "message": "Row skipped: no title."})
            continue

        records.append({
            "row": offset,
            "title": title,
            "description": rec["description"][:MAX_TEXT],
            "status": _norm_choice(rec["status"], STATUS_ALIASES, "status", offset, issues, default="open"),
            "risk_type": _norm_choice(rec["risk_type"], TYPE_ALIASES, "type", offset, issues, default="other"),
            "treatment": _norm_choice(
                rec["treatment"], TREATMENT_ALIASES, "treatment", offset, issues, default="mitigate"),
            "likelihood": _norm_scale(rec["likelihood"], "likelihood", offset, issues),
            "impact": _norm_scale(rec["impact"], "impact", offset, issues),
            "owner": rec["owner"].strip(),
            "control": rec["control"].strip(),
            "due_date": _norm_date(rec["due_date"], "due date", offset, issues),
            "identified_on": _norm_date(rec["identified_on"], "identified on", offset, issues),
            "jira_key": rec["jira_key"][:40].strip(),
            "mitigation_plan": rec["mitigation_plan"][:MAX_TEXT],
            "note": rec["note"][:MAX_TEXT],
        })
    return records, issues, None
