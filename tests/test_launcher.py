import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

os.environ.setdefault('ANDROID_AVD_HOME', '/tmp/android-preview-unit-test')
spec = importlib.util.spec_from_file_location('launcher', Path(__file__).resolve().parents[1] / 'docker/launcher.py')
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)

class LauncherTests(unittest.TestCase):
    def test_display_ready_without_xsetroot(self):
        with patch.object(launcher.socket, 'socket') as factory:
            conn = factory.return_value.__enter__.return_value
            self.assertTrue(launcher.x_display_ready())
            conn.connect.assert_called_once_with('/tmp/.X11-unix/X0')
            conn.connect.side_effect = OSError('not ready')
            self.assertFalse(launcher.x_display_ready())

    def test_numeric_config(self):
        with patch.dict(os.environ, {'X': '4096'}):
            self.assertEqual(launcher.integer_env('X', 2048, 8192), '4096')
        with patch.dict(os.environ, {'X': '99999'}):
            with self.assertRaises(ValueError):
                launcher.integer_env('X', 2048, 8192)

    def test_child_failure_is_not_silently_ignored(self):
        with patch.dict(launcher.children, {'VNC': Mock(poll=lambda: 1, returncode=1)}, clear=True):
            with self.assertRaisesRegex(RuntimeError, 'VNC exited'):
                launcher.check_children()

    def test_existing_avd_reused(self):
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            avd = home / 'AndroidPreview.avd'
            avd.mkdir()
            (avd/'config.ini').write_text('test=true')
            (home/'AndroidPreview.ini').write_text('path='+str(avd))
            with patch.object(launcher,'AVD_HOME',home), patch.object(launcher,'cleanup_avd_locks') as cleanup, patch.object(launcher.sp,'run') as run:
                launcher.ensure_avd()
                run.assert_not_called()
                cleanup.assert_called_once_with(avd)

    def test_cleanup_removes_only_known_locks(self):
        with tempfile.TemporaryDirectory() as d:
            avd = Path(d)
            (avd/'multiinstance.lock').write_text('old PID')
            directory = avd/'hardware-qemu.ini.lock'
            directory.mkdir()
            (directory/'pid').write_text('1234')
            (avd/'userdata-qemu.img').write_bytes(b'persistent')
            with patch.object(launcher,'assert_no_local_emulator'):
                launcher.cleanup_avd_locks(avd)
            self.assertFalse((avd/'multiinstance.lock').exists())
            self.assertFalse(directory.exists())
            self.assertEqual((avd/'userdata-qemu.img').read_bytes(),b'persistent')

    def test_cleanup_refuses_active_emulator(self):
        with tempfile.TemporaryDirectory() as d:
            avd = Path(d)
            lock = avd/'multiinstance.lock'
            lock.write_text('active')
            with patch.object(launcher,'assert_no_local_emulator',side_effect=RuntimeError('active')):
                with self.assertRaises(RuntimeError): launcher.cleanup_avd_locks(avd)
            self.assertTrue(lock.exists())

    def test_incomplete_avd_not_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d)
            (home/'AndroidPreview.avd').mkdir()
            with patch.object(launcher,'AVD_HOME',home), patch.object(launcher.sp,'run') as run:
                with self.assertRaisesRegex(RuntimeError,'Incomplete'):
                    launcher.ensure_avd()
                run.assert_not_called()

if __name__ == '__main__': unittest.main()
