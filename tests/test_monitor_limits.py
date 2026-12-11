import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path
from unittest.mock import patch

MONITOR = Path(__file__).resolve().parents[1] / 'build-tools/monitor'
loader = SourceFileLoader('monitor_limits', str(MONITOR))
spec = importlib.util.spec_from_loader(loader.name, loader)
monitor = importlib.util.module_from_spec(spec)
loader.exec_module(monitor)


class MonitorLimitsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        for directory in ('records', 'logs'):
            (self.base/directory).mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def history(self, number, age=0, status='success'):
        rid = f'{number:032x}'
        record = self.base/'records'/f'{rid}.json'
        log = self.base/'logs'/f'{rid}.log'
        record.write_text(json.dumps({'status': status}))
        log.write_bytes(b'build output')
        for path in (record, log):
            os.utime(path, (time.time()-age, time.time()-age))
        return rid, record, log

    def test_log_cap_across_chunks_and_exact_boundary(self):
        with patch.object(monitor, 'MAX_LOG_BYTES', 128):
            stream = io.BytesIO()
            log = monitor.BoundedLog(stream)
            log.write(b'a'*64)
            log.write(b'b'*64)
            self.assertEqual(stream.getvalue(), b'a'*64+b'b'*64)
            log.write(b'c')
            log.write(b'd'*1000)
            self.assertEqual(len(stream.getvalue()), 128)
            self.assertTrue(stream.getvalue().endswith(monitor.TRUNCATED))

    def test_noisy_command_keeps_stdout_and_exit_code(self):
        projects = self.base/'projects'
        project = projects/'app'
        project.mkdir(parents=True)
        size = monitor.MAX_LOG_BYTES + 12345
        env = dict(os.environ, PREVIEW_PROJECTS_DIR=str(projects), PREVIEW_MONITOR_DIR=str(self.base))
        env.pop('ANDROID_PREVIEW_MONITOR_ACTIVE', None)
        result = subprocess.run(
            [sys.executable, str(MONITOR), '--', sys.executable, '-c',
             f'import sys; sys.stdout.buffer.write(b"x"*{size}); sys.exit(7)'],
            cwd=project, env=env, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertEqual(result.stdout, b'x'*size)
        log = next((self.base/'logs').glob('*.log')).read_bytes()
        self.assertEqual(len(log), monitor.MAX_LOG_BYTES)
        self.assertTrue(log.endswith(monitor.TRUNCATED))
        record = json.loads(next((self.base/'records').glob('*.json')).read_text())
        self.assertEqual(record['exit_code'], 7)
        self.assertEqual(record['status'], 'failed')

    def test_retention_keeps_newest_and_removes_pairs(self):
        oldest = self.history(1, age=300)
        newer = self.history(2, age=200)
        newest = self.history(3, age=100)
        with patch.object(monitor, 'MAX_HISTORY', 2):
            monitor.prune_history(self.base)
        self.assertFalse(oldest[1].exists())
        self.assertFalse(oldest[2].exists())
        self.assertFalse((self.base/'records'/f'{oldest[0]}.lock').exists())
        self.assertTrue(newer[1].exists())
        self.assertTrue(newest[2].exists())

    def test_old_abandoned_runs_and_orphans_are_removed(self):
        rid, record, log = self.history(1, monitor.MAX_HISTORY_AGE+60, 'running')
        temporary = record.with_suffix('.tmp')
        temporary.write_text('{}')
        os.utime(temporary, (1, 1))
        orphan = self.base/'logs'/('b'*32+'.log')
        orphan.write_bytes(b'orphan')
        os.utime(orphan, (1, 1))
        unrelated = self.base/'logs'/'user-notes.log'
        unrelated.write_bytes(b'keep')
        monitor.prune_history(self.base)
        for path in (record, log, temporary, orphan):
            self.assertFalse(path.exists())
        self.assertTrue(unrelated.exists())

    def test_active_run_survives_cleanup_then_expires_after_unlock(self):
        rid, record, log = self.history(1, monitor.MAX_HISTORY_AGE+60, 'running')
        lock = self.base/'records'/f'{rid}.lock'
        with monitor.history_lock(lock) as acquired:
            self.assertTrue(acquired)
            monitor.prune_history(self.base)
            self.assertTrue(record.exists())
            self.assertTrue(log.exists())
        monitor.prune_history(self.base)
        self.assertFalse(record.exists())
        self.assertFalse(log.exists())

    def test_old_oversized_log_is_capped(self):
        _, _, log = self.history(1)
        log.write_bytes(b'x'*512)
        with patch.object(monitor, 'MAX_LOG_BYTES', 128):
            monitor.prune_history(self.base)
        self.assertEqual(log.stat().st_size, 128)
        self.assertTrue(log.read_bytes().endswith(monitor.TRUNCATED))


if __name__ == '__main__':
    unittest.main()
