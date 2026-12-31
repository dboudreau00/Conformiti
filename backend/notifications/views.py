from django.conf import settings
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import NotificationReceipt, WebhookDelivery
from .notifications import build, held, is_id, notices, public, receipt_key


class ChannelsView(APIView):
    """Which chat channels the deployment posts to (never configured from here); administrators also get the delivery
    log and a test post."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from . import webhooks

        from accounts import tenancy
        from accounts.models import Workspace

        names = [name for name, _ in webhooks.channels()]
        workspace = tenancy.current()
        own = [name for name, _ in webhooks.workspace_channels(workspace)]
        installation = [name for name, _ in webhooks.installation_channels()]
        body = {
            "slack": "slack" in names, "teams": "teams" in names,
            "source": "workspace" if own else ("installation" if names else "none"),
            "workspace_channels": own,
            "installation_channels": installation,
            "multi_workspace": Workspace.objects.filter(is_active=True).count() > 1,
            "shared_across_workspaces": bool(getattr(settings, "WEBHOOKS_SHARED_ACROSS_WORKSPACES", False)),
            "events": [{"event": e, "label": label, "enabled": webhooks.allowed(e)}
                       for e, label in webhooks.EVENTS.items() if e != "test"],
            "digest": request.user.digest,
            "digest_choices": [{"id": c, "label": label} for c, label in request.user.Digest.choices],
        }
        # WebhookDelivery is installation-wide (not a tenant model), so only a superuser may see it: a workspace
        # administrator would see other organisations' rows.
        if request.user.is_superuser:
            body["deliveries"] = [{
                "event": d.event, "channel": d.channel, "ok": d.ok, "response_code": d.response_code,
                "error": d.error, "at": d.created_at,
            } for d in WebhookDelivery.objects.all()[:10]]
        return Response(body)

    def post(self, request):
        from . import webhooks

        if not (request.user.is_superuser or request.user.can_manage_users):
            return Response({"detail": "Only an administrator can send a test message."}, status=403)
        attempted = webhooks.post_event(
            "test", "Conformiti test message",
            f"Sent by {request.user.get_full_name() or request.user.get_username()} from Settings › Notifications.",
            path="/settings", sync=True)
        if not attempted:
            return Response({"detail": "No Slack or Teams webhook is configured on this server."}, status=400)
        results = [{"channel": d.channel, "ok": d.ok, "response_code": d.response_code, "error": d.error}
                   for d in WebhookDelivery.objects.filter(event="test")[:len(attempted)]]
        return Response({"attempted": attempted, "results": results})


def _receipts(user, items):
    # Read and dismissed state is kept per occurrence: a notice dismissed once comes back the next time it applies.
    return {r.key: r for r in NotificationReceipt.objects.filter(user=user, key__in=[receipt_key(i) for i in items])}


class NotificationListView(APIView):
    """The caller's feed (``build``: dismissed occurrences already out, cut to its limit). ``unread`` counts the unread
    notices in ``results``, the page the bell shows, and never notices past it: opening the bell marks that page read,
    so a count that reached further would never come down to zero."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        items = build(request.user)
        receipts = _receipts(request.user, items)
        # Read as dismissals are held: a digest read once stays read while it only shrinks.
        seen = held(request.user, items, "seen_at")
        results, unread = [], 0
        for item in items:
            receipt = receipts.get(receipt_key(item))
            # ``build`` leaves dismissals out; this catches one stored since it ran, or a source that kept one in.
            if receipt and receipt.dismissed_at:
                continue
            read = receipt_key(item) in seen
            if not read:
                unread += 1
            results.append({**public(item), "read": read})
        return Response({"results": results, "unread": unread})


class NotificationMarkReadView(APIView):
    """Mark notices read: the occurrences named in ``ids`` (what the bell was showing), or with no ``ids`` the whole
    current feed. Only occurrences in the caller's current feed are marked, so receipts are never written from the
    client's word alone, and a notice that arrived after the screen was drawn stays unread. Answers how many notices
    in the feed are still unread."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        wanted = request.data.get("ids")
        if wanted is not None and not isinstance(wanted, list):
            return Response({"detail": "ids must be a list of notification ids."}, status=400)
        if wanted is not None:
            # Compared with the feed's own ids in memory; anything not shaped like one could never match.
            wanted = {i for i in wanted if is_id(i)}
        now = timezone.now()
        items = build(request.user)
        receipts = _receipts(request.user, items)
        seen = held(request.user, items, "seen_at")
        unread = 0
        for item in items:
            key = receipt_key(item)
            receipt = receipts.get(key)
            if receipt and receipt.dismissed_at:
                continue
            if wanted is None or key in wanted:
                NotificationReceipt.objects.update_or_create(user=request.user, key=key, defaults={"seen_at": now})
            elif key not in seen:
                unread += 1
        return Response({"unread": unread})


class NotificationDismissView(APIView):
    """Dismiss one occurrence of a notice, named by the ``id`` the feed gave it. It must be in the caller's current
    feed: that keeps made-up keys out of the receipt table, and a screen drawn before the notice moved on (a new due
    date, another outage) gets a 404 and reloads, instead of dismissing a newer occurrence it never showed. ``key`` is
    what an older bundle sends; it is matched the same way, so it only reaches a notice that does not recur, and the
    bare key of a notice that still applies under an occurrence, on the page or past it, is refused, so that tab
    reloads too. An occurrence the caller has already dismissed and that is no longer in the feed (a second tab, a
    retry after a lost answer) answers 200 and writes nothing: it is dismissed, and its receipt keeps the first time."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        missing = Response({"detail": "That notification is not in your feed."}, status=404)
        ident = str(request.data.get("id") or request.data.get("key") or "").strip()
        if not ident:
            return Response({"detail": "A notification id is required."}, status=400)
        if not is_id(ident):
            return missing
        items = build(request.user)
        if ident in {receipt_key(i) for i in items}:
            NotificationReceipt.objects.update_or_create(
                user=request.user, key=ident, defaults={"dismissed_at": timezone.now()},
            )
            return Response({"dismissed": ident})
        # Only a bare key can name a notice with an occurrence; it is checked against every notice, not only the page,
        # so a notice pushed past the limit is not reported as dismissed on the strength of an old receipt.
        if "@" not in ident and any(i["key"] == ident and receipt_key(i) != ident for i in notices(request.user)):
            return missing
        if NotificationReceipt.objects.filter(user=request.user, key=ident, dismissed_at__isnull=False).exists():
            return Response({"dismissed": ident})
        return missing
