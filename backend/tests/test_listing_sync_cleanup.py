import json
import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4
import pytest
from sqlalchemy import select, text
from app import listing_sync_cleanup as maintenance
from app.db import Session, engine
from app.models import AccessAudit
from app.operations_models import ListingSyncJob
from app.data_sync_models import DataSyncRun

FIXED = datetime(2026, 12, 4, 13, tzinfo=timezone.utc)

@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(maintenance, 'ROOT', tmp_path)
    monkeypatch.setattr(maintenance, 'now', lambda: FIXED)
    root = tmp_path / 'data/listing_sync'
    root.mkdir(parents=True)
    return root

def seed(root, status='succeeded', days=8, *, job=True, finished=True):
    ident = str(uuid4()); when = FIXED - timedelta(days=days)
    folder = root / ident; folder.mkdir()
    (folder / 'DE-page-1.json').write_text('{"items": []}')
    (folder / 'DE-state.json').write_text('{"scan_done": true}')
    for path in [*folder.iterdir(), folder]:
        os.utime(path, (when.timestamp(), when.timestamp()))
    if job:
        with Session.begin() as db:
            db.add(ListingSyncJob(id=ident, store='DemoStoreA', markets=['DE'], status=status, created_at=when-timedelta(days=1), finished_at=when if finished else None, heartbeat_at=when))
    return folder

def test_retention_dry_run_apply_and_repeat_preserve_database(workspace):
    old_success = seed(workspace); old_failure = seed(workspace, 'failed', 31)
    kept = [seed(workspace, 'succeeded', 7), seed(workspace, 'failed', 30), seed(workspace, 'queued', 90), seed(workspace, 'running', 90), seed(workspace, 'waiting', 90), seed(workspace, days=90, job=False), seed(workspace, days=90, finished=False)]
    with Session() as db:
        before = list(db.execute(select(ListingSyncJob.__table__).order_by(ListingSyncJob.id)))
    preview = maintenance.cleanup()
    assert preview['status'] == 'succeeded' and preview['eligible_directories'] == 2
    assert preview['eligible_files'] == 4 and preview['deleted_files'] == 0
    assert old_success.exists() and old_failure.exists()
    result = maintenance.cleanup(apply=True)
    assert result['status'] == 'succeeded' and result['deleted_directories'] == 2
    assert result['deleted_files'] == 4 and result['deleted_bytes'] == preview['eligible_bytes']
    assert not old_success.exists() and not old_failure.exists()
    assert all(p.exists() for p in kept)
    with Session() as db:
        assert list(db.execute(select(ListingSyncJob.__table__).order_by(ListingSyncJob.id))) == before
        audit = db.get(AccessAudit, result['log_id'])
        assert audit.action == maintenance.ACTION and audit.detail == result
    lines = [json.loads(s) for s in (maintenance.ROOT / result['log_file']).read_text().splitlines()]
    assert lines[0]['status'] == 'running' and lines[-1] == result
    assert len([r for r in lines if r.get('action') == 'deleted']) == 2
    again = maintenance.cleanup(apply=True)
    assert again['deleted_files'] == 0 and again['deleted_directories'] == 0

def test_recent_files_unknown_entries_and_pending_recovery_are_kept(workspace):
    recent = seed(workspace)
    os.utime(recent / 'DE-state.json', (FIXED.timestamp(), FIXED.timestamp()))
    foreign = seed(workspace); (foreign / 'notes.txt').write_text('keep')
    old = (FIXED-timedelta(days=8)).timestamp(); os.utime(foreign, (old, old))
    recovery = seed(workspace, 'failed', 40)
    with Session.begin() as db:
        db.add(DataSyncRun(id=str(uuid4()), store='DemoStoreA', kind='listing', mode='initialize', days=30, status='queued', start_at=FIXED, end_at=FIXED, actor='test', plans=[{'id': recovery.name, 'status': 'retry_pending'}]))
    result = maintenance.cleanup(apply=True)
    assert result['deleted_files'] == 0
    assert result['skipped'] == {'recent_files': 1, 'unexpected_files': 1, 'pending_recovery': 1}
    assert all(p.exists() for p in (recent, foreign, recovery))

def test_symlinks_and_nested_directories_never_followed(workspace):
    outside = workspace.parent / 'outside'; outside.mkdir()
    protected = outside / 'DE-state.json'; protected.write_text('never delete')
    file_link = seed(workspace); (file_link / 'DE-state.json').unlink(); (file_link / 'DE-state.json').symlink_to(protected)
    nested = seed(workspace); (nested / 'nested').mkdir()
    dir_link = seed(workspace)
    for f in dir_link.iterdir(): f.unlink()
    dir_link.rmdir(); dir_link.symlink_to(outside, target_is_directory=True)
    old = (FIXED-timedelta(days=8)).timestamp()
    for p in (file_link, nested): os.utime(p, (old, old))
    result = maintenance.cleanup(apply=True)
    assert result['deleted_files'] == 0 and protected.read_text() == 'never delete'
    assert dir_link.is_symlink() and nested.exists() and file_link.exists()
    assert result['status'] == 'partial'

def test_root_symlink_refused(workspace):
    workspace.rmdir(); target = workspace.parent / 'other'; target.mkdir()
    (target / 'important').write_text('keep'); workspace.symlink_to(target, target_is_directory=True)
    result = maintenance.cleanup(apply=True)
    assert result['status'] == 'failed' and result['deleted_files'] == 0
    assert (target / 'important').read_text() == 'keep'

def test_concurrent_cleanup_is_logged_and_skipped(workspace):
    old = seed(workspace)
    with engine.connect() as connection:
        connection.execute(text('SELECT pg_advisory_lock(hashtext(:key))'), {'key': maintenance.LOCK})
        try: result = maintenance.cleanup(apply=True)
        finally: connection.execute(text('SELECT pg_advisory_unlock(hashtext(:key))'), {'key': maintenance.LOCK})
    assert result['status'] == 'skipped_concurrent' and old.exists()

def test_partial_failure_logs_actual_deleted_files(workspace, monkeypatch):
    old = seed(workspace); unlink = os.unlink
    def fail(name, **kwargs):
        if name == 'DE-state.json': raise PermissionError('test failure')
        return unlink(name, **kwargs)
    monkeypatch.setattr(maintenance.os, 'unlink', fail)
    result = maintenance.cleanup(apply=True)
    assert result['status'] == 'partial'
    assert result['deleted_files'] == 1 and result['deleted_directories'] == 0
    assert old.exists() and (old / 'DE-state.json').exists()
    with Session() as db: assert db.get(AccessAudit, result['log_id']).detail['status'] == 'partial'

def test_daily_schedule_and_task_delegate(monkeypatch):
    from app.tasks import celery, listing_sync_cleanup_task
    schedule = celery.conf.beat_schedule['listing_sync_cleanup']
    assert celery.conf.timezone == 'Asia/Shanghai'
    assert schedule['task'] == 'erp.listing_sync_cleanup'
    assert schedule['schedule'].hour == {4} and schedule['schedule'].minute == {30}
    monkeypatch.setattr(maintenance, 'cleanup', lambda *, apply: {'status': 'succeeded', 'apply': apply})
    assert listing_sync_cleanup_task.run() == {'status': 'succeeded', 'apply': True}
