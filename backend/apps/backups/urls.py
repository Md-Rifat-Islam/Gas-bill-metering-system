from django.urls import path

from .views import BackupDownloadView, BackupListView, BackupRestoreView, TriggerBackupView

# restore-status/ is answered by RestoreMiddleware, so it has no route here.
urlpatterns = [
    path('', BackupListView.as_view(), name='backup-list'),
    path('run/', TriggerBackupView.as_view(), name='backup-run'),
    path('<int:pk>/download/', BackupDownloadView.as_view(), name='backup-download'),
    path('<int:pk>/restore/', BackupRestoreView.as_view(), name='backup-restore'),
]