import os

from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.utils import log_action

from .models import Backup
from .permissions import BackupPermission
from .restore import is_active, register_files, write_status
from .serializers import BackupSerializer
from .tasks import run_backup, run_restore


class BackupListView(generics.ListAPIView):
    """GET /api/v1/settings/backups/ — most recent first."""
    queryset = Backup.objects.all().select_related('triggered_by')
    serializer_class = BackupSerializer
    permission_classes = [IsAuthenticated, BackupPermission]

    def list(self, request, *args, **kwargs):
        register_files()
        return super().list(request, *args, **kwargs)


class TriggerBackupView(APIView):
    """POST /api/v1/settings/backups/run/"""
    permission_classes = [IsAuthenticated, BackupPermission]

    def post(self, request):
        if is_active():
            return Response({'detail': 'A restore is in progress.'}, status=status.HTTP_409_CONFLICT)
        backup = Backup.objects.create(trigger='manual', triggered_by=request.user)
        # Queue after commit, or the worker may look for the row before it exists.
        transaction.on_commit(lambda: run_backup.delay(backup.id))
        log_action(request.user, 'backups', backup.id, 'CREATE', None, {'trigger': 'manual'})
        return Response(BackupSerializer(backup).data, status=status.HTTP_202_ACCEPTED)


class BackupRestoreView(APIView):
    """
    POST /api/v1/settings/backups/{id}/restore/
    body: { "confirm": "RESTORE", "include_media": true }
    """
    permission_classes = [IsAuthenticated, BackupPermission]

    def post(self, request, pk):
        backup = get_object_or_404(Backup, pk=pk)
        if request.data.get('confirm') != 'RESTORE':
            return Response({'detail': 'Type RESTORE to confirm.'}, status=status.HTTP_400_BAD_REQUEST)
        if backup.status != 'completed' or not backup.file_path or not os.path.isfile(backup.file_path):
            return Response({'detail': 'This backup file is not available.'}, status=status.HTTP_400_BAD_REQUEST)
        if is_active() or Backup.objects.filter(status__in=['pending', 'running']).exists():
            return Response({'detail': 'A backup or restore is already in progress.'},
                            status=status.HTTP_409_CONFLICT)

        include_media = bool(request.data.get('include_media', True))
        email = request.user.email
        log_action(request.user, 'backups', backup.id, 'UPDATE', None,
                   {'restore_requested': True, 'include_media': include_media})
        write_status('queued', 'Waiting for the worker…')
        transaction.on_commit(lambda: run_restore.delay(backup.id, include_media, email))
        return Response({'state': 'queued'}, status=status.HTTP_202_ACCEPTED)


class BackupDownloadView(APIView):
    """GET /api/v1/settings/backups/{id}/download/"""
    permission_classes = [IsAuthenticated, BackupPermission]

    def get(self, request, pk):
        backup = get_object_or_404(Backup, pk=pk)
        if backup.status != 'completed' or not backup.file_path:
            return Response(
                {'detail': 'This backup is not ready to download yet.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return FileResponse(
            open(backup.file_path, 'rb'),
            as_attachment=True,
            filename=os.path.basename(backup.file_path),
        )