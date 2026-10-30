"""Per-queue worker coverage and persisted backlog, without paths or secrets."""
from datetime import datetime, timezone

import sqlalchemy as sa

from .paths import resource_dirs
from database.core import Media
from database.background_models import BackgroundRemovalJob
from database.import_models import DirectoryImport, DirectoryImportFolder, DirectoryImportItem
from database.library_models import AlphaBackfillItem, AlphaBackfillJob
from database.maintenance_models import EmailAction, MaintenanceItem, MaintenanceJob, StorageMigrationItem, StorageMigrationJob
from database.metadata import LocalTagJob, MetadataJob, MetadataJobItem

HEARTBEAT_EXPIRY_SECONDS = 60


def _stamp(path):
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
    except (OSError, ValueError):
        return None


def mark_success(name):
    if name != 'email':
        raise ValueError('unsupported queue success marker')
    cache = resource_dirs()['cache']
    cache.mkdir(parents=True, exist_ok=True)
    (cache / f'worker-success-{name}').touch()


def _counts(session, source, status, pending, created, *, failures=None):
    failed = failures if failures is not None else status == 'failed'
    row = session.execute(sa.select(sa.func.count().filter(pending), sa.func.min(created).filter(pending),
                                    sa.func.count().filter(failed)).select_from(source)).one()
    return row[0], row[1], row[2]


def _success(session, model, timestamp, condition):
    return session.scalar(sa.select(sa.func.max(timestamp)).select_from(model).where(condition))


def queue_health(session):
    from workers.runner import QUEUE_GROUPS
    moment = datetime.now(timezone.utc)
    cache = resource_dirs()['cache']
    groups = []
    for group, queues in QUEUE_GROUPS.items():
        stamp = _stamp(cache / f'worker-heartbeat-{group}')
        age = max(0, (moment - stamp).total_seconds()) if stamp else None
        groups.append({'id': group, 'queues': list(queues),
                       'status': 'ready' if age is not None and age <= HEARTBEAT_EXPIRY_SECONDS else 'stale',
                       'heartbeatAt': stamp.isoformat() if stamp else None})

    stats = {}
    stats['background_removal'] = (*_counts(session, BackgroundRemovalJob, BackgroundRemovalJob.status,
        sa.and_(BackgroundRemovalJob.status.in_(['queued', 'processing']), BackgroundRemovalJob.expires_at > moment),
        BackgroundRemovalJob.created_at), None, None)
    stats['thumbnail'] = (*_counts(session, Media, Media.status,
        Media.status.in_(['pending', 'processing']), Media.created_at),
        _success(session, Media, Media.ready_at, Media.status == 'ready'), 'media.ready_at')
    joined = sa.join(MetadataJobItem, MetadataJob, MetadataJobItem.job_id == MetadataJob.id)
    stats['metadata'] = (*_counts(session, joined, MetadataJobItem.status,
        MetadataJobItem.status.in_(['queued', 'running']), MetadataJob.created_at),
        _success(session, MetadataJob, MetadataJob.updated_at, MetadataJob.status == 'ready'), 'completed metadata job')
    stats['local_tags'] = (*_counts(session, LocalTagJob, LocalTagJob.status,
        LocalTagJob.status.in_(['queued', 'running']), LocalTagJob.created_at),
        _success(session, LocalTagJob, LocalTagJob.updated_at, LocalTagJob.status == 'ready'), 'ready local tag job')
    joined = sa.join(AlphaBackfillItem, AlphaBackfillJob, AlphaBackfillItem.job_id == AlphaBackfillJob.id)
    stats['alpha'] = (*_counts(session, joined, AlphaBackfillItem.status,
        sa.and_(AlphaBackfillItem.status.in_(['pending', 'processing']), AlphaBackfillJob.status.in_(['queued', 'running'])),
        AlphaBackfillJob.created_at),
        _success(session, AlphaBackfillJob, AlphaBackfillJob.updated_at, AlphaBackfillJob.status == 'completed'),
        'completed alpha job')
    stats['email'] = (*_counts(session, EmailAction, EmailAction.status,
        sa.and_(EmailAction.status.in_(['queued', 'sending']), EmailAction.consumed_at.is_(None),
                EmailAction.expires_at > moment), EmailAction.created_at),
        _stamp(cache / 'worker-success-email'), 'success marker since upgrade')
    joined = sa.join(MaintenanceItem, MaintenanceJob, MaintenanceItem.job_id == MaintenanceJob.id)
    stats['rebuild'] = (*_counts(session, joined, MaintenanceItem.status,
        sa.and_(MaintenanceItem.status.in_(['pending', 'processing']), MaintenanceJob.kind == 'rebuild',
                MaintenanceJob.status == 'running'), MaintenanceJob.created_at,
        failures=sa.and_(MaintenanceItem.status == 'failed', MaintenanceJob.kind == 'rebuild')),
        _success(session, MaintenanceJob, MaintenanceJob.updated_at,
                 sa.and_(MaintenanceJob.kind == 'rebuild', MaintenanceJob.status == 'completed')),
        'completed rebuild job')
    joined = sa.join(StorageMigrationItem, StorageMigrationJob, StorageMigrationItem.job_id == StorageMigrationJob.id)
    stats['storage'] = (*_counts(session, joined, StorageMigrationItem.status,
        sa.and_(StorageMigrationItem.status.in_(['pending', 'processing']), StorageMigrationJob.status == 'running'),
        StorageMigrationJob.created_at),
        _success(session, StorageMigrationJob, StorageMigrationJob.updated_at, StorageMigrationJob.status == 'completed'),
        'completed storage job')
    file_join = sa.join(DirectoryImportItem, DirectoryImport, DirectoryImportItem.job_id == DirectoryImport.id)
    folder_join = sa.join(DirectoryImportFolder, DirectoryImport, DirectoryImportFolder.job_id == DirectoryImport.id)
    active = DirectoryImport.status.in_(['queued', 'running'])
    a = _counts(session, file_join, DirectoryImportItem.status,
                sa.and_(DirectoryImportItem.status.in_(['pending', 'processing']), active), DirectoryImport.created_at)
    b = _counts(session, folder_join, DirectoryImportFolder.status,
                sa.and_(DirectoryImportFolder.status == 'pending', active), DirectoryImport.created_at)
    oldest = min((value for value in (a[1], b[1]) if value is not None), default=None)
    stats['import'] = (a[0] + b[0], oldest, a[2] + b[2],
        _success(session, DirectoryImport, DirectoryImport.updated_at, DirectoryImport.status == 'completed'),
        'completed import job')

    queues = []
    for name, (pending, oldest, failed, success, source) in stats.items():
        covering = [group for group in groups if name in group['queues'] and group['status'] == 'ready']
        latest = max((group['heartbeatAt'] for group in covering), default=None)
        group = ('background-removal' if name == 'background_removal' else
                 'local-tags' if name == 'local_tags' else name if name in ('metadata', 'import', 'thumbnail') else 'general')
        queues.append({'id': name, 'status': 'ready' if covering else 'stale',
                       'activeGroups': [entry['id'] for entry in covering], 'heartbeatAt': latest,
                       'pendingCount': pending, 'oldestPendingAt': oldest.isoformat() if oldest else None,
                       'oldestPendingAgeSeconds': max(0, int((moment - oldest).total_seconds())) if oldest else None,
                       'failedCount': failed, 'lastSuccessfulAt': success.isoformat() if success else None,
                       'successSource': source, 'restartQueue': group})
    return {'heartbeatExpirySeconds': HEARTBEAT_EXPIRY_SECONDS, 'groups': groups, 'items': queues}
