"""Model rows to manifest dicts and the export ZIP; ``manifest.py`` holds the Django-free half."""
import csv
import io
import zipfile
from pathlib import Path

from django.db.models import Q
from django.utils import timezone

from config.csvsafe import csv_safe
from notifications.wording import count_of

from . import manifest as mf
from .models import PackageEvidence
from .snapshot import pinned_file, refuse_if_pin_quarantined

GENERATOR = "Conformiti"

VERIFIER = Path(__file__).with_name("verifier.py")


def _read_chunks(fh, size=64 * 1024):
    while True:
        chunk = fh.read(size)
        if not chunk:
            return
        yield chunk


# Formats that are compressed already. Deflating them again is most of what a large export spends its time on, inside
# one request, and makes the bundle no smaller: they are stored as they are.
PACKED_SUFFIXES = (".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".zip", ".docx", ".xlsx", ".pptx", ".odt", ".ods",
                   ".odp", ".gz", ".7z", ".mp4", ".mov")


def _worth_deflating(name):
    return not str(name).lower().endswith(PACKED_SUFFIXES)


def _member_info(name, stamp, compressed=False):
    """A ZipInfo marked 0644: Python writes a member with no mode as 0600, unreadable to another account."""
    info = zipfile.ZipInfo(name, date_time=stamp)
    info.external_attr = 0o644 << 16
    if compressed:
        info.compress_type = zipfile.ZIP_DEFLATED
    return info


def _iso(value):
    return value.isoformat() if value else None


def control_payload(row):
    return {
        "ordinal": row.ordinal,
        "framework_key": row.framework_key,
        "framework_name": row.framework_name,
        "framework_version": row.framework_version,
        "category_key": row.category_key,
        "category_name": row.category_name,
        "control_ref": row.control_ref,
        "title": row.title,
        "objective": row.objective,
        "management_status": row.mgmt_status,
        "management_status_label": row.mgmt_status_display,
        "owner": row.owner_name,
        "note": row.note,
        "included_by": row.included_by_name,
        "design_conclusion": row.design_conclusion,
        "operating_conclusion": row.operating_conclusion,
        "not_tested_reason": row.not_tested_reason,
        "auditor_note": row.auditor_note,
        "concluded_by": row.concluded_by_name,
        "concluded_at": _iso(row.concluded_at),
        "management_response": row.management_response,
        "population": {
            "size": row.population_size,
            "source": row.population_source,
            "sampling_method": row.sampling_method,
        },
        "evidence": [evidence_payload(e) for e in row.evidence.all()],
        "samples": [sample_payload(s) for s in row.samples.all() if s.sealed_in],
    }


def sample_payload(row):
    """Results are workpaper data written after sealing, so at seal they read 'pending'."""
    return {
        "ordinal": row.ordinal,
        "identifier": row.identifier,
        "description": row.description,
        "population_ref": row.population_ref,
        "evidence": row.evidence_name,
        "evidence_path": row.evidence.member_path if row.evidence_id else None,
        "selected_by": row.selected_by_name,
        "selected_at": _iso(row.selected_at),
        "result": row.result,
        "exception_note": row.exception_note,
    }


def evidence_payload(row):
    """No folder path, stored filename or storage key: they would hand back the unauthenticated route to the bytes."""
    return {
        "ordinal": row.ordinal,
        "document": row.document_name,
        "version": row.pinned_version,
        "status": row.doc_status,
        "status_label": row.doc_status_display,
        "size_bytes": row.size_bytes,
        "hash_algorithm": row.hash_algorithm,
        "sha256": row.content_sha256,
        "last_reviewed": _iso(row.last_reviewed),
        "next_review_date": _iso(row.next_review_date),
        "covers_from": _iso(row.covers_from),
        "covers_to": _iso(row.covers_to),
        "is_population": row.is_population,
        "note": row.evidence_note,
        "linked_by": row.linked_by_name,
        "linked_at": _iso(row.evidence_linked_at),
        "pinned_by": row.pinned_by_name,
        "pinned_at": _iso(row.snapshot_at),
        "path": row.member_path,
    }


def package_payload(package):
    return {
        "id": package.pk,
        "name": package.name,
        "engagement": package.engagement,
        "audit_firm": package.audit_firm,
        "assurance_type": package.assurance_type,
        "assurance_type_label": package.get_assurance_type_display(),
        "framework": package.framework.key if package.framework_id else None,
        "scope": sorted(c.key for c in package.scope.all()),
        "scope_note": package.scope_note,
        "period_start": _iso(package.period_start),
        "period_end": _iso(package.period_end),
        "assertion": package.assertion,
        "asserted_by": package.asserted_by_name,
        "asserted_at": _iso(package.asserted_at),
        "sealed_by": package.sealed_by_name,
        "sealed_at": _iso(package.sealed_at),
        "created_by": package.created_by_name,
        "created_at": _iso(package.created_at),
        "generator": GENERATOR,
        "workspace": ({
            "slug": package.workspace.slug,
            "name": package.workspace.name,
        } if package.workspace_id else None),
        "prior": ({
            "id": package.prior_package.pk,
            "name": package.prior_package.name,
            "sealed_at": _iso(package.prior_package.sealed_at),
            "manifest_sha256": package.prior_package.manifest_sha256,
        } if package.prior_package_id else None),
    }


def assign_paths(package):
    """Give every row its ordinal and bundle path. Called once, at seal, so the manifest names each file before a bundle
    exists and a regenerated bundle keeps the digest."""
    for c_index, control in enumerate(package.controls.all().order_by("control_ref", "pk"), start=1):
        control.ordinal = c_index
        control.save(update_fields=["ordinal"])
        directory = mf.member_directory(c_index, control.control_ref)
        for e_index, row in enumerate(control.evidence.all().order_by("document_name", "pk"), start=1):
            row.ordinal = e_index
            row.member_path = f"{directory}/{mf.safe_member_name(row.document_name, row.storage_name, e_index)}"
            row.save(update_fields=["ordinal", "member_path"])
        for s_index, sample in enumerate(control.samples.all().order_by("identifier", "pk"), start=1):
            sample.ordinal = s_index
            sample.sealed_in = True
            sample.save(update_fields=["ordinal", "sealed_in"])


def build_manifest(package):
    """The manifest dict for a package whose paths are already assigned."""
    controls = list(
        package.controls.all().prefetch_related("evidence", "samples__evidence")
        .order_by("ordinal", "control_ref")
    )
    return mf.build_manifest(package_payload(package), [control_payload(c) for c in controls])


def _csv_bytes(header, rows):
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(header)
    for row in rows:
        writer.writerow(csv_safe(row))
    return buffer.getvalue().encode("utf-8-sig")


def controls_csv(package):
    header = [
        "Framework", "Version", "Category", "Control ID", "Title", "Objective",
        "Management status at seal", "Design conclusion", "Operating conclusion",
        "Not-tested reason", "Concluded by", "Concluded at", "Auditor note",
        "Management response", "Evidence count", "Population source",
        "Population size", "Population stated as", "Sampling method",
        "Samples", "Sample passes", "Sample exceptions", "Samples not tested",
        "Sampling note",
    ]
    rows = []
    for c in package.controls.all().prefetch_related("evidence", "samples"):
        evidence = list(c.evidence.all())
        samples = list(c.samples.all())
        rows.append([
            c.framework_name, c.framework_version, c.category_name, c.control_ref,
            c.title, c.objective, c.mgmt_status_display,
            c.get_design_conclusion_display(), c.get_operating_conclusion_display(),
            c.not_tested_reason, c.concluded_by_name, _iso(c.concluded_at) or "",
            c.auditor_note, c.management_response, len(evidence),
            "yes" if any(e.is_population for e in evidence) else "no",
            c.population_size if c.population_size is not None else "",
            c.population_source, c.get_sampling_method_display() if c.sampling_method else "",
            len(samples),
            sum(1 for s in samples if s.result == "pass"),
            sum(1 for s in samples if s.result == "fail"),
            sum(1 for s in samples if s.result == "not_tested"),
            c.sampling_note,
        ])
    return _csv_bytes(header, rows)


def samples_csv(package):
    from .models import PackageSample

    header = [
        "Control ID", "Item", "Description", "Population reference",
        "Evidence document", "Path in bundle", "In sealed manifest",
        "Listed by", "Listed at", "Result", "Exception note", "Tested by", "Tested at",
    ]
    rows = []
    for s in PackageSample.objects.filter(
        package_control__package=package
    ).select_related("package_control", "evidence").order_by("package_control__ordinal", "ordinal", "identifier"):
        rows.append([
            s.package_control.control_ref, s.identifier, s.description, s.population_ref,
            s.evidence_name, s.evidence.member_path if s.evidence_id else "",
            "yes" if s.sealed_in else "no",
            s.selected_by_name, _iso(s.selected_at) or "",
            s.get_result_display(), s.exception_note,
            s.tested_by_name, _iso(s.tested_at) or "",
        ])
    return _csv_bytes(header, rows)


def evidence_csv(package, actual):
    """``actual`` maps evidence id -> digest computed while writing the bundle."""
    header = [
        "Control ID", "Document", "Version at pin", "Document status at pin",
        "Covers from", "Covers to", "Population source", "Bytes",
        "SHA-256 at seal", "SHA-256 at export", "Integrity",
        "Pinned by", "Pinned at", "Linked by", "Linked at", "Evidence note",
        "Path in bundle",
    ]
    rows = []
    for row in PackageEvidence.objects.filter(
        package_control__package=package
    ).select_related("package_control").order_by("package_control__ordinal", "ordinal"):
        now = actual.get(row.pk)
        if now is None:
            verdict = "MISSING"
        elif now == row.content_sha256:
            verdict = "OK"
        else:
            verdict = "ALTERED"
        rows.append([
            row.package_control.control_ref, row.document_name, row.pinned_version,
            row.doc_status_display, _iso(row.covers_from) or "", _iso(row.covers_to) or "",
            "yes" if row.is_population else "no", row.size_bytes,
            row.content_sha256, now or "", verdict,
            row.pinned_by_name, _iso(row.snapshot_at) or "",
            row.linked_by_name, _iso(row.evidence_linked_at) or "",
            row.evidence_note, row.member_path,
        ])
    return _csv_bytes(header, rows)


#: The most entries trail.csv carries; a package with more says so in the README and the export summary.
TRAIL_LIMIT = 50_000
TRAIL_HEADER = ["Timestamp", "Actor", "Action", "Record type", "Record id", "Detail"]


def trail_rows(package):
    """``(rows, total)``: the package documents' audit entries from the period start (all when it has none) up to now,
    oldest first, at most TRAIL_LIMIT, and how many there were. No IP addresses: this file leaves the building."""
    from audit.models import AuditLog

    document_ids = {
        str(pk) for pk in PackageEvidence.objects.filter(
            package_control__package=package, document__isnull=False
        ).values_list("document_id", flat=True)
    }
    entries = AuditLog.objects.filter(object_type="documents", object_id__in=document_ids)
    if package.period_start:
        entries = entries.filter(timestamp__gte=package.period_start)
    rows = [
        [e.timestamp.isoformat(), e.user.get_username() if e.user_id else "",
         e.action, e.object_type, e.object_id, e.detail]
        for e in entries.select_related("user").order_by("timestamp", "pk")[:TRAIL_LIMIT]
    ]
    total = len(rows) if len(rows) < TRAIL_LIMIT else entries.count()
    return rows, total


def trail_csv(package):
    return _csv_bytes(TRAIL_HEADER, trail_rows(package)[0])


def readme_text(package, digest, summary):
    lines = [
        f"{package.name}",
        "=" * len(package.name),
        "",
        "An audit package exported from Conformiti.",
        "",
        f"Engagement       {package.engagement or '-'}",
        f"Audit firm       {package.audit_firm or '-'}",
        f"Assurance type   {package.get_assurance_type_display()}",
        f"Framework        {package.framework.name if package.framework_id else '-'}",
        f"Period           {_iso(package.period_start) or '-'} to {_iso(package.period_end) or '-'}",
        f"Assembled by     {package.created_by_name} on {_iso(package.created_at)}",
        f"Sealed by        {package.sealed_by_name} on {_iso(package.sealed_at)}",
        f"Exported         {timezone.now().isoformat()}",
        *([f"Predecessor      {package.prior_package.name} "
           f"(manifest sha256 {package.prior_package.manifest_sha256 or '-'})"]
          if package.prior_package_id else []),
        "",
        f"Controls         {summary['controls']}",
        f"Evidence files   {summary['items']}",
        f"Not tested       {summary['not_tested']}",
        f"Sample items     {summary['samples']} ({count_of(summary['sample_exceptions'], 'exception')})",
        *([f"Audit trail      trail.csv holds the first {summary['trail_shown']} of "
           f"{summary['trail_entries']} entries, oldest first; ask the organisation for the rest"]
          if summary.get("trail_truncated") else []),
        "",
        "MANAGEMENT ASSERTION",
        "--------------------",
        package.assertion or "(none recorded)",
        "",
        "SEGREGATION",
        "-----------",
        "Conclusions in controls.csv were recorded by the auditor named against",
        "each row. Nobody at the assessed organisation can edit them: the API",
        "accepts a conclusion only from the account the package was issued to.",
        "The management response column is the organisation's reply and is",
        "written by the organisation.",
        "",
        "samples.csv lists every sampled item. Items marked 'In sealed manifest:",
        "yes' were listed by the organisation before sealing and are part of the",
        "manifest digest; the others are the auditor's own selections. Every",
        "result and exception note was recorded by the auditor named on the row.",
        "",
        "VERIFYING THIS BUNDLE",
        "---------------------",
        "The manifest digest for this package is:",
        f"  {digest}",
        "",
        "1. Check the manifest against the digest published to you separately:",
        "     sha256sum manifest.json          (Windows: certutil -hashfile manifest.json SHA256)",
        "   It must equal the digest above and the one in MANIFEST.sha256.",
        "",
        "2. Check every file in this bundle:",
        "     sha256sum -c SHA256SUMS",
        "",
        "3. Optional, if your policy allows running a script received from a",
        "   client (it is read-only, stdlib-only, and extracts nothing):",
        "     python3 verify.py .",
        "",
        *(_signature_lines(package)),
        "WHAT THIS DOES AND DOES NOT PROVE",
        "---------------------------------",
        *([
            "The digests prove the files in this bundle are the files that were",
            "sealed; the signature proves the manifest was signed by the holder of",
            "the organisation's signing key at the time of sealing. Compare the key",
            "fingerprint above with the one the organisation published. What the",
            "signature cannot prove is that the key was never stolen: the seal entry",
            "in the organisation's audit trail, which records this digest, is the",
            "other half of the binding.",
        ] if package.manifest_signature else [
            "The digests prove the files in this bundle are the files that were",
            "sealed. They do NOT prove who produced them: this bundle carries no",
            "cryptographic signature, so anyone able to rewrite the bundle could",
            "rewrite manifest.json, SHA256SUMS and MANIFEST.sha256 consistently.",
            "The binding to a moment is the seal entry in the organisation's audit",
            "trail, which records this digest, and the digest you were given out of",
            "band. Compare them.",
        ]),
        "",
        "Access to the live package expires; this bundle does not. Treat it as",
        "the confidential material it is.",
        "",
        "INTEGRITY AT EXPORT",
        "-------------------",
        summary["integrity_line"],
        "",
    ]
    return ("\n".join(lines)).encode("utf-8")


def _rotated_key_lines(package):
    """Said when the signing key has changed since the seal: this export is then signed by a key other than the
    manifest's, and verify.py will ask for it to be trusted."""
    from . import signing

    now = signing.current_key_info(create=False)
    if not now.get("fingerprint") or now["fingerprint"] == signing.fingerprint(package.signing_public_key):
        return []
    return [
        "The organisation's key changed after this package was sealed, so SHA256SUMS",
        "was signed by the newer key (its fingerprint, to confirm with them):",
        f"  {now['fingerprint']}",
        "Run verify.py with both:  --trust <fingerprint above> --trust <fingerprint of manifest.json>",
    ]


def _signature_lines(package):
    if not package.manifest_signature:
        return []
    from . import signing

    return [
        "SIGNATURE",
        "---------",
        "manifest.json is signed (Ed25519, detached) with the organisation's",
        f"signing key {package.signing_key_id}. Its fingerprint (sha256 of the raw key):",
        f"  {signing.fingerprint(package.signing_public_key)}",
        "The key is in signing-key.pub and the signature in manifest.sig.",
        "SHA256SUMS carries its own signature (SHA256SUMS.sig, key in",
        "sums-key.pub) made when this bundle was exported. That one covers",
        "every file listed in it, including controls.csv and samples.csv,",
        "which hold the conclusions recorded after the seal.",
        "verify.py checks it with nothing installed, and fails when the two",
        "signatures were made by different keys, because a key that travels",
        "inside a bundle can be swapped. To have it check against the key the",
        "organisation gave you:  python3 verify.py --trust <fingerprint> .",
        *_rotated_key_lines(package),
        "openssl agrees:",
        "     base64 -d manifest.sig > manifest.sig.bin",
        "     openssl pkeyutl -verify -pubin -inkey signing-key.pub -rawin \\",
        "        -in manifest.json -sigfile manifest.sig.bin",
        "The organisation publishes the fingerprint at Settings > About and at",
        "GET /api/signing-keys/ on their installation; better still, get it",
        "from them out of band and compare.",
        "",
    ]


def write_bundle(package, fh):
    """Stream the ZIP into ``fh``. Returns a summary dict."""
    rows = list(
        PackageEvidence.objects.filter(package_control__package=package)
        .select_related("package_control", "document")
        .order_by("package_control__ordinal", "ordinal")
    )
    sealed_at = package.sealed_at or timezone.now()
    stamp = (sealed_at.year, sealed_at.month, sealed_at.day,
             sealed_at.hour, sealed_at.minute, sealed_at.second)

    actual = {}
    members = {}

    with zipfile.ZipFile(fh, "w", zipfile.ZIP_DEFLATED) as zf:
        def write(name, data):
            zf.writestr(_member_info(name, stamp, compressed=True), data)
            members[name] = mf.sha256_hex(data)

        # Like every byte route, refuse a file the scanner matched after sealing (the document's, or the archived
        # version a row pinned): it must not reach the auditor inside the ZIP, so the whole export is refused with the
        # file named.
        for row in rows:
            refuse_if_pin_quarantined(row)

        for row in rows:
            if not row.member_path:
                continue
            digest = None
            # The bytes this row sealed, not whatever the document holds now.
            sealed_file, _ = pinned_file(row)
            if sealed_file:
                info = _member_info(row.member_path, stamp, compressed=_worth_deflating(row.member_path))
                try:
                    source = sealed_file.open("rb")
                except (FileNotFoundError, OSError, ValueError):
                    source = None
                if source is not None:
                    import hashlib
                    sha = hashlib.sha256()
                    try:
                        with zf.open(info, "w") as target:
                            for chunk in _read_chunks(source):
                                sha.update(chunk)
                                target.write(chunk)
                    finally:
                        source.close()
                    digest = sha.hexdigest()
                    members[row.member_path] = digest
            actual[row.pk] = digest

        altered = sum(1 for r in rows if actual.get(r.pk) not in (None, r.content_sha256))
        missing = sum(1 for r in rows if actual.get(r.pk) is None)
        # Either conclusion, as controls.csv shows it: a control tested for design and not yet for operation is not
        # tested.
        not_tested = package.controls.filter(
            Q(design_conclusion="not_tested") | Q(operating_conclusion="not_tested")).count()
        if altered or missing:
            integrity_line = (
                f"DISCREPANCIES: {altered} altered, {missing} missing. "
                "The bytes in this bundle are NOT the bytes that were sealed. "
                "See the Integrity column in evidence.csv."
            )
        else:
            integrity_line = "OK: every file matches the digest recorded when the package was sealed."

        from .models import PackageSample
        sample_rows = PackageSample.objects.filter(package_control__package=package)
        summary = {
            "items": len(rows), "altered": altered, "missing": missing,
            "controls": package.controls.count(), "not_tested": not_tested,
            "samples": sample_rows.count(),
            "sample_exceptions": sample_rows.filter(result="fail").count(),
            "integrity_line": integrity_line,
        }

        # The sealed manifest, byte-for-byte as it was stored.
        manifest_bytes = (package.manifest_json or "").encode("utf-8")
        if not manifest_bytes:
            manifest_bytes = mf.canonical_bytes(build_manifest(package))
        digest = mf.sha256_hex(manifest_bytes)
        write("manifest.json", manifest_bytes)
        write("MANIFEST.sha256", f"{digest}  manifest.json\n".encode("utf-8"))
        if package.manifest_signature:
            from . import signing
            write("manifest.sig", (package.manifest_signature + "\n").encode("ascii"))
            write("signing-key.pub",
                  signing.public_pem(signing.public_from_b64(package.signing_public_key)).encode("ascii"))

        write("controls.csv", controls_csv(package))
        write("evidence.csv", evidence_csv(package, actual))
        write("samples.csv", samples_csv(package))
        trail, trail_total = trail_rows(package)
        summary["trail_entries"], summary["trail_shown"] = trail_total, len(trail)
        summary["trail_truncated"] = trail_total > len(trail)
        write("trail.csv", _csv_bytes(TRAIL_HEADER, trail))
        write("INTEGRITY.txt", (integrity_line + "\n").encode("utf-8"))
        write("README.txt", readme_text(package, digest, summary))
        # Failing here is deliberate: the README tells the reader to run verify.py.
        write("verify.py", VERIFIER.read_bytes())

        # Last, so it can describe everything else.
        checksums = "".join(
            f"{members[name]}  {name}\n" for name in sorted(members)
        ).encode("utf-8")
        zf.writestr(_member_info("SHA256SUMS", stamp), checksums)

        # manifest.sig covers manifest.json alone; this signature over SHA256SUMS covers the files written at export
        # (controls.csv, samples.csv, trail.csv).
        from . import signing

        sums_signature = signing.sign_bytes(checksums)
        if sums_signature is not None:
            signature_b64, _kid, public_b64 = sums_signature
            zf.writestr(_member_info("SHA256SUMS.sig", stamp),
                        (signature_b64 + "\n").encode("ascii"))
            zf.writestr(_member_info("sums-key.pub", stamp),
                        signing.public_pem(signing.public_from_b64(public_b64)).encode("ascii"))

    summary["manifest_sha256"] = digest
    return summary
