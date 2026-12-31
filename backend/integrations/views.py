from django.db import transaction
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import AUDITOR_REFUSED, ONLY_ADMINISTRATORS, is_external_auditor

from .jira import JiraError, board_issues, verify
from .models import JiraBoard, JiraIntegration
from .serializers import JiraBoardSerializer, JiraConfigSerializer


class CanManageIntegrations(BasePermission):
    message = ONLY_ADMINISTRATORS

    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.can_manage_users)


class ManageOrReadOnly(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        if not (u and u.is_authenticated):
            return False
        if is_external_auditor(u):
            self.message = AUDITOR_REFUSED
            return False
        self.message = ONLY_ADMINISTRATORS
        return True if request.method in SAFE_METHODS else u.can_manage_users


class JiraConfigView(APIView):
    permission_classes = [CanManageIntegrations]

    def get(self, request):
        return Response(JiraConfigSerializer(JiraIntegration.get_solo()).data)

    def patch(self, request):
        with transaction.atomic():
            # The settings as they stand now, held until this edit commits: two edits take turns, and the second keeps
            # or clears the token by the address the first left, rather than writing back the copy it read before.
            config = JiraIntegration.objects.select_for_update().get(pk=JiraIntegration.get_solo().pk)
            ser = JiraConfigSerializer(config, data=request.data, partial=True)
            ser.is_valid(raise_exception=True)
            ser.save()
        return Response(JiraConfigSerializer(config).data)


class JiraTestView(APIView):
    permission_classes = [CanManageIntegrations]

    def post(self, request):
        try:
            return Response({"detail": verify(JiraIntegration.get_solo())})
        except JiraError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class JiraBoardViewSet(viewsets.ModelViewSet):
    """Tracked boards; ``issues`` proxies server-side so the API token never reaches the browser."""
    queryset = JiraBoard.objects.all()
    serializer_class = JiraBoardSerializer
    permission_classes = [ManageOrReadOnly]

    def perform_create(self, serializer):
        serializer.save(added_by=self.request.user)

    # No permission_classes here on purpose: on an action they REPLACE the viewset's pair, which is what
    # refuses the issued external auditor (otherwise they could read the backlog through the stored API token).
    @action(detail=True, methods=["get"])
    def issues(self, request, pk=None):
        board = self.get_object()
        try:
            data = board_issues(JiraIntegration.get_solo(), board.board_id)
        except JiraError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_502_BAD_GATEWAY)
        return Response(data)
