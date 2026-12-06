"""Roll-forward and the year-over-year diff. ``diff`` reads only the two packages' own snapshots, never a live control,
so it works years later against sealed rows."""
from django.db import transaction

from documents.access import accessible_folder_ids

from .models import EvidencePackage
from .snapshot import pin_document, snapshot_control


def chain(package):
    """Every predecessor, nearest first; bounded so a cycle written into the database cannot hang a request."""
    out, seen, current = [], {package.pk}, package.prior_package
    while current is not None and current.pk not in seen and len(out) < 50:
        out.append(current)
        seen.add(current.pk)
        current = current.prior_package
    return out


def would_cycle(package, prior):
    if prior is None:
        return False
    if prior.pk == package.pk:
        return True
    return any(p.pk == package.pk for p in chain(prior))


def _evidence_key(row):
    """How artefacts match across years: by live document when both still point at one, else by name."""
    return ("doc", row.document_id) if row.document_id else ("name", row.document_name)


def _control_key(row):
    return ("ctl", row.control_id) if row.control_id else ("ref", row.framework_key, row.control_ref)


def _evidence_diff(current, prior):
    """Pair this year's artefacts with last year's. Rows can share a key, so each key holds a list: identical content
    pairs first, the rest pair in order as changes (keying by name alone loses rows, by name and hash hides changes)."""
    def grouped(rows):
        groups = {}
        for e in rows:
            groups.setdefault(_evidence_key(e), []).append(e)
        return groups

    cur, old = grouped(current.evidence.all()), grouped(prior.evidence.all())
    added, changed, same, matched = [], [], [], set()
    for k, rows in cur.items():
        available = list(old.get(k, []))
        unmatched = []
        for row in rows:
            twin = next((o for o in available if o.content_sha256 == row.content_sha256), None)
            if twin is None:
                unmatched.append(row)
            else:
                available.remove(twin)
                matched.add(id(twin))
                same.append(row)
        for row in unmatched:
            if available:
                partner = available.pop(0)
                matched.add(id(partner))
                changed.append((partner, row))
            else:
                added.append(row)
    removed = [o for rows in old.values() for o in rows if id(o) not in matched]
    return added, removed, changed, same


def _exception_still_open(row):
    """Open unless a conclusion is "no exceptions" and neither one notes exceptions."""
    conclusions = (row.design_conclusion, row.operating_conclusion)
    return "exceptions" in conclusions or "no_exceptions" not in conclusions


def _had_exception(row):
    return "exceptions" in (row.design_conclusion, row.operating_conclusion)


def _ev(row):
    return {"id": row.pk, "document": row.document_name, "version": row.pinned_version,
            "sha256": row.content_sha256}


def diff(package):
    """The comparison against ``package.prior_package`` (None without one), from snapshot columns only."""
    prior = package.prior_package
    if prior is None:
        return None
    cur_rows = {_control_key(r): r for r in package.controls.all().prefetch_related("evidence", "samples")}
    old_rows = {_control_key(r): r for r in prior.controls.all().prefetch_related("evidence", "samples")}

    added = [cur_rows[k] for k in cur_rows if k not in old_rows]
    removed = [old_rows[k] for k in old_rows if k not in cur_rows]
    kept = []
    # Last year's exceptions are counted over every prior control, once each. A control dropped since keeps its
    # exception in the count and is counted apart: leaving scope shows neither that it was fixed nor that it still fails.
    totals = {"evidence_added": 0, "evidence_removed": 0, "evidence_changed": 0, "evidence_same": 0,
              "prior_exceptions": sum(1 for r in old_rows.values() if _had_exception(r)),
              "prior_exceptions_open": 0,
              "prior_exceptions_dropped": sum(1 for r in removed if _had_exception(r))}
    for k, row in cur_rows.items():
        old = old_rows.get(k)
        if old is None:
            continue
        e_added, e_removed, e_changed, e_same = _evidence_diff(row, old)
        totals["evidence_added"] += len(e_added)
        totals["evidence_removed"] += len(e_removed)
        totals["evidence_changed"] += len(e_changed)
        totals["evidence_same"] += len(e_same)
        prior_exception = _had_exception(old)
        if prior_exception and _exception_still_open(row):
            totals["prior_exceptions_open"] += 1
        kept.append({
            "id": row.pk, "prior_id": old.pk, "control_ref": row.control_ref, "title": row.title,
            "status_then": old.mgmt_status_display, "status_now": row.mgmt_status_display,
            "owner_then": old.owner_name, "owner_now": row.owner_name,
            "prior_design_conclusion": old.design_conclusion,
            "prior_operating_conclusion": old.operating_conclusion,
            "prior_auditor_note": old.auditor_note,
            "prior_exception": prior_exception,
            "prior_samples": old.samples.count(), "samples": row.samples.count(),
            "evidence": {
                "added": [_ev(e) for e in e_added],
                "removed": [_ev(e) for e in e_removed],
                "changed": [{"then": _ev(a), "now": _ev(b)} for a, b in e_changed],
                "same": len(e_same),
            },
        })
    kept.sort(key=lambda r: r["control_ref"])

    def scope(pkg):
        return sorted(c.key for c in pkg.scope.all())

    return {
        "prior": {
            "id": prior.pk, "name": prior.name, "status": prior.status,
            "engagement": prior.engagement, "period_start": prior.period_start,
            "period_end": prior.period_end, "sealed_at": prior.sealed_at,
            "manifest_sha256": prior.manifest_sha256,
        },
        "scope": {
            "added": sorted(set(scope(package)) - set(scope(prior))),
            "removed": sorted(set(scope(prior)) - set(scope(package))),
        },
        "controls": {
            "added": [{"id": r.pk, "control_ref": r.control_ref, "title": r.title} for r in
                      sorted(added, key=lambda r: r.control_ref)],
            "removed": [{"id": r.pk, "control_ref": r.control_ref, "title": r.title,
                         "prior_design_conclusion": r.design_conclusion,
                         "prior_operating_conclusion": r.operating_conclusion,
                         "prior_exception": _had_exception(r)} for r in
                        sorted(removed, key=lambda r: r.control_ref)],
            "kept": kept,
        },
        "totals": {
            "controls_added": len(added), "controls_removed": len(removed), "controls_kept": len(kept),
            **totals,
        },
    }


def roll_forward(prior, user, name=None, engagement=None):
    """Open next year's draft from a sealed or withdrawn package: controls re-snapshotted, linked evidence pinned where
    the person can see it. Conclusions, samples and the request list are NOT copied: they belong to their engagement."""
    if prior.status == EvidencePackage.Status.DRAFT:
        raise ValueError("Roll forward from a sealed package; a draft has nothing fixed to roll from.")
    full = (user.get_full_name() or user.get_username())[:200]
    visible = accessible_folder_ids(user)
    skipped = []
    with transaction.atomic():
        package = EvidencePackage.objects.create(
            name=(name or f"{prior.name} (roll-forward)")[:160],
            engagement=(engagement if engagement is not None else prior.engagement)[:160],
            audit_firm=prior.audit_firm, framework=prior.framework,
            assurance_type=prior.assurance_type, scope_note=prior.scope_note,
            prior_package=prior, created_by=user, created_by_name=full,
        )
        package.scope.set(prior.scope.all())
        for old in prior.controls.select_related("control__category__framework").order_by("ordinal", "control_ref"):
            control = old.control
            if control is None:
                continue
            row = snapshot_control(package, control, user, note=old.note)
            for link in control.evidence_links.select_related("document", "linked_by"):
                if link.document.folder_id not in visible:
                    # Counted against the control, not named: see add_controls.
                    skipped.append({"control": control.control_id, "reason": "not visible to you"})
                    continue
                pin_document(row, link.document, user, link=link)
    return package, skipped
