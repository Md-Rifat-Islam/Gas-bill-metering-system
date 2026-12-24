"""
Restore a backup zip (db.sql + media/) over the current data.

Progress lives in a JSON file, not the database: the restore replaces the
database, so a status row would be wiped half way through.
"""
import json
import logging
import os
import shutil
import subprocess
import tempfile
import time
import zipfile
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.db import connections
from django.http import JsonResponse
from django.utils import timezone

logger = logging.getLogger('django')

BACKUPS_DIR = Path(settings.BASE_DIR) / 'backups'
STATUS_FILE = BACKUPS_DIR / 'restore_status.json'
STALE_SECONDS = 3600   # a killed worker must not lock the system forever

# Empties the schema inside the same transaction that loads the dump, so a
# failed load rolls everything back. Needs only table ownership.
DROP_SQL = """
DO $$ DECLARE r record; BEGIN
  FOR r IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
    EXECUTE format('DROP TABLE IF EXISTS public.%I CASCADE', r.tablename);
  END LOOP;
  FOR r IN SELECT sequencename FROM pg_sequences WHERE schemaname = 'public' LOOP
    EXECUTE format('DROP SEQUENCE IF EXISTS public.%I CASCADE', r.sequencename);
  END LOOP;
END $$;
"""


# ── Status ────────────────────────────────────────────────────────────────────
def read_status():
    try:
        data = json.loads(STATUS_FILE.read_text())
    except (OSError, ValueError):
        return {'state': 'idle'}
    if data.get('state') in ('queued', 'running') and time.time() - data.get('updated', 0) > STALE_SECONDS:
        data.update(state='failed', message='The restore did not finish. Check the Celery worker log.')
    return data


def write_status(state, message):
    BACKUPS_DIR.mkdir(exist_ok=True)
    tmp = STATUS_FILE.with_suffix('.tmp')
    tmp.write_text(json.dumps({'state': state, 'message': message, 'updated': time.time()}))
    os.replace(tmp, STATUS_FILE)


def is_active():
    return read_status().get('state') in ('queued', 'running')


class RestoreMiddleware:
    """Blocks the API while data is being replaced, and serves the status
    without authentication (the user table is unavailable at that moment)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        status = read_status()
        if request.path.endswith('/settings/backups/restore-status/'):
            return JsonResponse(status)
        if status.get('state') == 'running':
            return JsonResponse(
                {'detail': 'The system is being restored. Please try again in a few minutes.'},
                status=503,
            )
        return self.get_response(request)


# ── Helpers ───────────────────────────────────────────────────────────────────
def register_files():
    """Lists any backup zip on disk that has no row (rows revert on restore,
    and a zip copied onto a new server has none)."""
    from .models import Backup

    if Backup.objects.filter(status__in=['pending', 'running']).exists():
        return                                   # a zip may still be half written
    known = set(Backup.objects.values_list('file_path', flat=True))
    for path in BACKUPS_DIR.glob('backup_*.zip'):
        if str(path) in known:
            continue
        made = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.get_current_timezone())
        row = Backup.objects.create(
            status='completed', trigger='manual', file_path=str(path),
            file_size_bytes=path.stat().st_size, completed_at=made,
        )
        Backup.objects.filter(pk=row.pk).update(started_at=made)


def check_archive(path):
    with zipfile.ZipFile(path) as zf:
        if zf.testzip() is not None:
            raise RuntimeError('The backup file is damaged.')
        if 'db.sql' not in zf.namelist():
            raise RuntimeError('The backup file has no db.sql.')
        with zf.open('db.sql') as sql:
            if not any(b'django_migrations' in line for line in sql):
                raise RuntimeError('db.sql is not a dump of this system.')


def extract_media(zf, target):
    """Unpacks media/ into target. Returns the number of files."""
    target.mkdir(parents=True)
    root = target.resolve()
    count = 0
    for name in zf.namelist():
        if not name.startswith('media/') or name.endswith('/'):
            continue
        out = (target / name[len('media/'):]).resolve()
        if root not in out.parents:
            raise RuntimeError('Unsafe file path in the backup.')
        out.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(name) as src, open(out, 'wb') as dst:
            shutil.copyfileobj(src, dst)
        count += 1
    return count


def load_database(sql_path):
    db = settings.DATABASES['default']
    env = os.environ.copy()
    if db.get('PASSWORD'):
        env['PGPASSWORD'] = db['PASSWORD']
    env['PGOPTIONS'] = '-c lock_timeout=60s'    # fail instead of hanging
    result = subprocess.run(
        ['psql', '-X', '-q', '-v', 'ON_ERROR_STOP=1', '--single-transaction',
         '-h', db.get('HOST') or 'localhost', '-p', str(db.get('PORT') or 5432),
         '-U', db.get('USER') or 'postgres', '-d', db['NAME'],
         '-c', DROP_SQL, '-f', str(sql_path)],
        env=env, capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f'psql failed: {result.stderr.strip()[-2000:]}')


# ── Restore ───────────────────────────────────────────────────────────────────
def perform_restore(backup_id, include_media, user_email):
    from apps.audit.utils import log_action
    from django.contrib.auth import get_user_model
    from .models import Backup
    from .tasks import run_backup

    db_done = False
    staging = None
    write_status('running', 'Taking a safety backup…')
    try:
        path = Path(Backup.objects.get(id=backup_id).file_path)
        check_archive(path)

        safety = Backup.objects.create(trigger='manual')
        run_backup(safety.id)                    # raises if it fails: stop here

        write_status('running', 'Restoring data…')
        media_root = Path(settings.MEDIA_ROOT)
        stamp = timezone.now().strftime('%Y%m%d_%H%M%S')
        with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(path) as zf:
            sql_path = Path(tmp) / 'db.sql'
            with zf.open('db.sql') as src, open(sql_path, 'wb') as dst:
                for line in src:
                    if line.strip() != b'CREATE SCHEMA public;':   # schema is kept
                        dst.write(line)
            if include_media:
                staging = media_root.parent / f'media_restore_{stamp}'
                if extract_media(zf, staging) == 0:
                    shutil.rmtree(staging)
                    staging = None               # nothing to restore: keep current files
            connections.close_all()
            load_database(sql_path)
            db_done = True

        if staging:
            if media_root.exists():
                media_root.rename(media_root.parent / f'media_before_restore_{stamp}')
            staging.rename(media_root)
            staging = None

        connections.close_all()
        call_command('migrate', interactive=False, verbosity=0)   # older backup, newer code

        Backup.objects.filter(status__in=['pending', 'running']).delete()
        register_files()                         # brings the safety backup back
        try:
            user = get_user_model().objects.filter(email=user_email).first()
            log_action(user, 'backups', backup_id, 'UPDATE', None,
                       {'restored_from': path.name, 'include_media': include_media})
        except Exception:
            logger.exception('Restore done, but the audit entry failed')
        write_status('done', f'Restored from {path.name}.')
    except Exception:
        logger.exception('Restore failed')
        write_status('failed', (
            'The database was restored, but a later step failed. Check the Celery worker log.'
            if db_done else
            'Restore failed and your data was not changed. Check the Celery worker log.'
        ))
        raise
    finally:
        if staging and staging.exists():
            shutil.rmtree(staging, ignore_errors=True)