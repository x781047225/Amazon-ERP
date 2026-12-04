"""Retain successful scan files 7 days and failed scans 30 days; never delete DB data."""
import argparse
import json
import os
import re
import stat
from collections import Counter
from datetime import timedelta
from uuid import UUID, uuid4
from sqlalchemy import select, text
from .db import Session, engine
from .models import AccessAudit, now
from .operations_models import ListingSyncJob
from .data_sync_models import DataSyncRun
from .settings import ROOT

RETENTION = {'succeeded': 7, 'failed': 30}
FILES = re.compile(r'[A-Z]{2}-(?:page-\d+|state|windows|first|count-mismatch)\.json(?:\.tmp)?\Z')
ACTION = 'listing_sync_cleanup'
LOCK = 'erp:listing-sync-cleanup'


def eligibility(job, instant):
    if job is None:
        return 'unknown_job', None
    days = RETENTION.get(job.status)
    if days is None or job.finished_at is None:
        return 'unfinished', None
    cutoff = instant - timedelta(days=days)
    if job.finished_at >= cutoff:
        return 'retained', None
    if job.heartbeat_at and job.heartbeat_at >= cutoff:
        return 'recent_activity', None
    return None, cutoff


def inventory(fd, cutoff):
    """Only flat, recognized regular files. Never follow a link or recurse."""
    result = []
    if os.fstat(fd).st_mtime >= cutoff.timestamp():
        return 'recent_files', []
    for name in sorted(os.listdir(fd)):
        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode) or not (FILES.fullmatch(name) or name == '.DS_Store'):
            return 'unexpected_files', []
        if info.st_mtime >= cutoff.timestamp():
            return 'recent_files', []
        result.append((name, info.st_size, info.st_blocks * 512))
    return None, result


def cleanup(*, apply=False):
    instant = now()
    run_id = str(uuid4())
    folder = ROOT / 'data/listing_sync'
    log_folder = ROOT / 'logs/listing_sync_cleanup'
    log_folder.mkdir(parents=True, exist_ok=True)
    log_path = log_folder / (run_id + '.jsonl')
    report = {'run_id': run_id, 'mode': 'apply' if apply else 'dry_run', 'status': 'running',
              'started_at': instant.isoformat(), 'retention_days': RETENTION,
              'eligible_directories': 0, 'eligible_files': 0, 'eligible_bytes': 0,
              'deleted_directories': 0, 'deleted_files': 0, 'deleted_bytes': 0,
              'released_allocated_bytes': 0, 'skipped': {}, 'errors': [],
              'log_file': str(log_path.relative_to(ROOT))}
    skipped = Counter()
    with Session.begin() as db:
        event = AccessAudit(actor='maintenance', action=ACTION, target=run_id, detail=dict(report))
        db.add(event)
        db.flush()
        report['log_id'] = event.id
    with log_path.open('x', encoding='utf-8') as log:
        def record(value):
            log.write(json.dumps(value, ensure_ascii=False) + '\n')
            log.flush()
            os.fsync(log.fileno())
        record(report)
        # Session advisory lock prevents simultaneous manual/daily cleaners and releases on crash.
        with engine.connect() as gate:
            locked = False
            root_fd = None
            try:
                locked = gate.scalar(text('SELECT pg_try_advisory_lock(hashtext(:key))'), {'key': LOCK})
                if not locked:
                    report['status'] = 'skipped_concurrent'
                elif not folder.exists() and not folder.is_symlink():
                    report['status'] = 'succeeded'
                else:
                    root_fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                    for name in sorted(os.listdir(root_fd)):
                        try:
                            if str(UUID(name)) != name:
                                raise ValueError()
                        except ValueError:
                            skipped['non_task_entry'] += 1
                            continue
                        try:
                            with Session.begin() as db:
                                job = db.get(ListingSyncJob, name)
                                reason, cutoff = eligibility(job, instant)
                                if reason:
                                    skipped[reason] += 1
                                    continue
                                # Same gates as coordinator resume and scan enqueue/resume_child.
                                for key in ('data-sync:' + job.store + ':listing', 'listing-scan:' + job.store):
                                    db.execute(text('SELECT pg_advisory_xact_lock(hashtext(:key))'), {'key': key})
                                job = db.scalar(select(ListingSyncJob).where(ListingSyncJob.id == name).with_for_update().execution_options(populate_existing=True))
                                reason, cutoff = eligibility(job, instant)
                                if reason:
                                    skipped[reason] += 1
                                    continue
                                parents = db.scalars(select(DataSyncRun).where(DataSyncRun.store == job.store, DataSyncRun.kind == 'listing', DataSyncRun.status.notin_(['succeeded', 'failed', 'cancelled'])))
                                if any(any(p.get('id') == name for p in (r.plans or [])) for r in parents):
                                    skipped['pending_recovery'] += 1
                                    continue
                                fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=root_fd)
                                try:
                                    reason, files = inventory(fd, cutoff)
                                    if reason:
                                        skipped[reason] += 1
                                        continue
                                    size = sum(v[1] for v in files)
                                    report['eligible_directories'] += 1
                                    report['eligible_files'] += len(files)
                                    report['eligible_bytes'] += size
                                    record({'task_id': name, 'status': job.status, 'finished_at': job.finished_at.isoformat(), 'action': 'delete_started' if apply else 'would_delete', 'files': len(files), 'bytes': size})
                                    if apply:
                                        for filename, length, allocated in files:
                                            os.unlink(filename, dir_fd=fd)
                                            report['deleted_files'] += 1
                                            report['deleted_bytes'] += length
                                            report['released_allocated_bytes'] += allocated
                                        os.rmdir(name, dir_fd=root_fd)
                                        report['deleted_directories'] += 1
                                        record({'task_id': name, 'action': 'deleted', 'files': len(files), 'bytes': size})
                                finally:
                                    os.close(fd)
                        except Exception as exc:
                            error = {'task_id': name, 'error': type(exc).__name__, 'message': str(exc)}
                            report['errors'].append(error)
                            record(error)
                    report['status'] = 'partial' if report['errors'] else 'succeeded'
            except Exception as exc:
                report['status'] = 'failed'
                report['errors'].append({'error': type(exc).__name__, 'message': str(exc)})
            finally:
                if root_fd is not None:
                    os.close(root_fd)
                if locked:
                    gate.execute(text('SELECT pg_advisory_unlock(hashtext(:key))'), {'key': LOCK})
                report['skipped'] = dict(skipped)
                report['finished_at'] = now().isoformat()
                record(report)
                with Session.begin() as db:
                    event = db.get(AccessAudit, report['log_id'])
                    event.detail = dict(report)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='Delete eligible files; default is dry run.')
    result = cleanup(apply=parser.parse_args().apply)
    print(json.dumps(result, ensure_ascii=False))
    raise SystemExit(1 if result['status'] in ('failed', 'partial') else 0)
