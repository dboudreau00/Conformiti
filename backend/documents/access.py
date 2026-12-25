from .models import ACCESS_RANK, MANAGE, VIEW, Folder, FolderPermission


def bulk_effective_access(user, folders):
    """``{folder_id: level}`` in three queries; must always agree with ``Folder.effective_access``."""
    folders = list(folders)
    if not folders or not (user and user.is_authenticated):
        return {f.id: None for f in folders}
    if user.is_superuser or user.can_manage_folders:
        return {f.id: MANAGE for f in folders}

    parent_of = dict(Folder.objects.values_list("id", "parent_id"))
    clause = FolderPermission.objects.filter(user=user)
    if getattr(user, "role_id", None):
        from django.db.models import Q
        clause = FolderPermission.objects.filter(Q(user=user) | Q(role_id=user.role_id))
    granted = {}
    for folder_id, level in clause.values_list("folder_id", "access_level"):
        if ACCESS_RANK[level] > ACCESS_RANK[granted.get(folder_id)]:
            granted[folder_id] = level

    base = VIEW if user.can_view_all else None
    out = {}
    for folder in folders:
        best = MANAGE if folder.owner_id == user.id else base
        node, hops = folder.id, 0
        while node is not None and hops < 64:
            level = granted.get(node)
            if level and ACCESS_RANK[level] > ACCESS_RANK[best]:
                best = level
            node = parent_of.get(node)
            hops += 1
        if user.is_auditor and ACCESS_RANK[best] > ACCESS_RANK[VIEW]:
            best = VIEW
        out[folder.id] = best
    return out


def visible_documents(user):
    """The documents the user may at least view. A serializer's document field is narrowed to this on a write, so a
    document the caller cannot see is answered exactly as one that is not there."""
    from .models import Document

    if not (user and user.is_authenticated):
        return Document.objects.none()
    return Document.objects.filter(folder_id__in=accessible_folder_ids(user))


def scope_document_field(serializer, name="document", keep=None):
    """Narrow ``serializer``'s document field for a write. ``keep`` is a document id that stays choosable whatever the
    caller sees: the one the row already holds, so saving the row back does not need access to it."""
    from django.db.models import Q

    from .models import Document

    field = serializer.fields.get(name)
    request = serializer.context.get("request")
    if field is None or request is None or request.method in ("GET", "HEAD", "OPTIONS"):
        return
    allowed = visible_documents(getattr(request, "user", None))
    if keep is not None:
        allowed = Document.objects.filter(Q(pk__in=allowed.values("pk")) | Q(pk=keep))
    field.queryset = allowed


def accessible_folder_ids(user):
    """Ids of the folders the user may at least view: grants expanded to all descendants, plus each folder they own.
    Ownership is manage on that folder only (``Folder.effective_access``), so it is not expanded."""
    if not (user and user.is_authenticated):
        return set()
    if user.is_superuser or user.can_view_all or user.can_manage_folders:
        return set(Folder.objects.values_list("id", flat=True))

    seed = set(FolderPermission.objects.filter(user=user).values_list("folder_id", flat=True))
    if getattr(user, "role_id", None):
        seed |= set(
            FolderPermission.objects.filter(role_id=user.role_id).values_list("folder_id", flat=True)
        )
    owned = set(Folder.objects.filter(owner=user).values_list("id", flat=True))

    expanded, frontier = set(seed), set(seed)
    while frontier:
        children = set(Folder.objects.filter(parent_id__in=frontier).values_list("id", flat=True))
        children -= expanded
        expanded |= children
        frontier = children
    return expanded | owned
