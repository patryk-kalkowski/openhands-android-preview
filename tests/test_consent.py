"""Consent must precede every backend mutation, including monitor installation."""
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stdout
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import start


class ConsentTests(unittest.TestCase):
    def test_enter_or_yes_accepts(self):
        for answer in ('y', 'YES', ' tak ', 't', '', '   ', 'n', 'no', 'maybe'):
            with self.subTest(answer=answer), redirect_stdout(io.StringIO()):
                result = start.confirm_agent_changes('dev', ['Set ADB'], interactive=True, read=lambda _: answer)
                self.assertEqual(result, answer.strip().lower() in ('', 'y', 'yes', 'tak', 't'))

    def test_unattended_run_never_reads_or_assumes_consent(self):
        with patch('builtins.input') as read, redirect_stdout(io.StringIO()):
            self.assertFalse(start.confirm_agent_changes('dev', ['Set ADB'], interactive=False))
            read.assert_not_called()

    def test_explicit_flag_allows_unattended_run_and_prints_plan(self):
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertTrue(start.confirm_agent_changes('dev', ['Set ADB'], approved=True, interactive=False))
        self.assertIn('Set ADB', output.getvalue())
        self.assertIn('--accept-agent-changes', output.getvalue())

    def test_eof_and_interrupt_decline(self):
        for exc in (EOFError(), KeyboardInterrupt()):
            with self.subTest(exception=type(exc).__name__), patch('builtins.input', side_effect=exc), redirect_stdout(io.StringIO()):
                self.assertFalse(start.confirm_agent_changes('dev', ['Set ADB'], interactive=True))


class AgentConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.stack.enter_context(redirect_stdout(io.StringIO()))
        self.labels = {
            'com.docker.compose.project': 'development',
            'com.docker.compose.service': 'agent',
            'com.docker.compose.project.working_dir': str(self.root),
            'com.docker.compose.project.config_files': 'compose.yaml',
        }
        self.agent = {'Name': '/dev', 'Config': {'Labels': self.labels}}
        self.envfile = self.root / '.env'
        self.envfile.write_text('MODEL_URL=http://configured-model:11434\n')
        self.override = self.root / 'compose.android-preview.yaml'
        self.config = {
            'services': {'agent': {'environment': {'MODEL_URL': 'http://configured-model:11434'}, 'networks': {'default': None}}},
            'networks': {'default': {'name': 'development_default'}},
        }
        self.resolved = copy.deepcopy(self.config)
        self.resolved['services']['agent']['environment']['ADB_SERVER_SOCKET'] = start.ADB
        self.resolved['services']['agent']['networks'] = {'default': {'gw_priority': 100}, 'android_preview_external': {'gw_priority': 0}}
        self.plan = {'bindir': '/state/android-preview/bin', 'tools': ['gradle'], 'environment': {'PATH': '/state/android-preview/bin:/usr/bin'}, 'install': True}
        self.ready = self.stack.enter_context(patch.object(start, 'adb_ready', side_effect=[False, True]))
        self.stack.enter_context(patch.object(start, 'agent_api_ready', return_value=True))
        self.planner = self.stack.enter_context(patch.object(start, 'wrapper_plan', return_value=self.plan))
        self.installer = self.stack.enter_context(patch.object(start, 'install_wrapper'))
        self.confirm = self.stack.enter_context(patch.object(start, 'confirm_agent_changes', return_value=True))
        self.output = self.stack.enter_context(patch.object(start, 'out', side_effect=[json.dumps(self.config), json.dumps(self.resolved)]))
        self.run = self.stack.enter_context(patch.object(start, 'run'))
        # File-permission behavior is covered by the existing Linux rollback test.
        self.write = self.stack.enter_context(patch.object(start, 'write_private', side_effect=lambda p, data: p.write_bytes(data)))

    def connect(self, **kwargs):
        return start.connect_agent(['docker'], self.agent, {}, 'preview-net', '/state', '/projects', **kwargs)

    def custom_envfiles(self):
        first = self.root / 'common.env'
        last = self.root / 'deployment.env'
        first.write_text('REVIEW_SETTING=base\n')
        last.write_text('MODEL_URL=http://configured-model:11434\n')
        self.labels['com.docker.compose.project.environment_file'] = f'{first},{last}'
        return first, last

    def test_decline_leaves_all_files_and_container_untouched(self):
        before = self.envfile.read_bytes()
        self.confirm.return_value = False
        self.assertFalse(self.connect())
        self.assertEqual(self.envfile.read_bytes(), before)
        self.assertEqual(set(self.root.iterdir()), {self.envfile})
        self.write.assert_not_called()
        self.installer.assert_not_called()
        self.run.assert_not_called()
        plan = '\n'.join(self.confirm.call_args.args[1])
        for text in ('preview-net', start.ADB, str(self.envfile), str(self.override), 'Recreate only Compose service agent'):
            self.assertIn(text, plan)

    def test_accept_applies_only_after_consent(self):
        def accepted(*args, **kwargs):
            self.write.assert_not_called()
            self.installer.assert_not_called()
            self.run.assert_not_called()
            return True
        self.confirm.side_effect = accepted
        self.assertTrue(self.connect())
        self.installer.assert_called_once()
        self.assertIn('COMPOSE_FILE=', self.envfile.read_text())
        self.assertTrue(self.override.is_file())
        self.assertTrue(list(self.root.glob('.env.backup-*')))
        self.assertEqual(self.run.call_args.args[0][-5:], ['up', '-d', '--no-deps', '--no-build', 'agent'])

    def test_custom_envfiles_preserved_for_config_and_recreation(self):
        first, last = self.custom_envfiles()
        default_before = self.envfile.read_bytes()
        first_before = first.read_bytes()
        self.assertTrue(self.connect())
        self.assertEqual(self.envfile.read_bytes(), default_before)
        self.assertEqual(first.read_bytes(), first_before)
        self.assertIn('COMPOSE_FILE=', last.read_text())
        self.assertIn('MODEL_URL=http://configured-model:11434', last.read_text())
        commands = [c.args[0] for c in self.output.call_args_list + self.run.call_args_list]
        for command in commands:
            self.assertEqual([command[i+1] for i, v in enumerate(command) if v == '--env-file'], [str(first), str(last)])
            self.assertEqual(command[command.index('--project-directory')+1], str(self.root))

    def test_failed_recreation_restores_custom_envfile_and_uses_it_for_rollback(self):
        first, last = self.custom_envfiles()
        before = last.read_bytes()
        self.run.side_effect = [subprocess.CalledProcessError(1, ['docker']), None]
        with self.assertRaisesRegex(RuntimeError, 'previous Compose files restored'):
            self.connect()
        self.assertEqual(last.read_bytes(), before)
        self.assertFalse(self.override.exists())
        rollback = self.run.call_args.args[0]
        self.assertEqual([rollback[i+1] for i, v in enumerate(rollback) if v == '--env-file'], [str(first), str(last)])
        self.assertIn('compose.yaml', rollback)
        self.assertNotIn(str(self.override), rollback)

    def test_missing_original_envfile_stops_before_prompt_or_changes(self):
        self.labels['com.docker.compose.project.environment_file'] = str(self.root / 'missing.env')
        with self.assertRaisesRegex(RuntimeError, 'environment file is missing'):
            self.connect()
        self.confirm.assert_not_called()
        self.installer.assert_not_called()
        self.write.assert_not_called()

    def test_current_installation_needs_no_prompt_or_writes(self):
        self.ready.side_effect = None
        self.ready.return_value = True
        self.plan.update(environment={}, install=False)
        self.assertTrue(self.connect())
        self.confirm.assert_not_called()
        self.installer.assert_not_called()
        self.write.assert_not_called()
        self.run.assert_not_called()

    def test_monitor_only_update_is_gated_without_recreation(self):
        self.ready.side_effect = None
        self.ready.return_value = True
        self.plan['environment'] = {}
        self.confirm.return_value = False
        self.assertFalse(self.connect())
        self.installer.assert_not_called()
        self.confirm.return_value = True
        self.assertTrue(self.connect())
        self.installer.assert_called_once()
        self.run.assert_not_called()
        self.write.assert_not_called()

    def test_keep_agent_never_plans_installs_or_prompts(self):
        self.ready.side_effect = None
        self.ready.return_value = True
        self.assertTrue(self.connect(allow_change=False))
        self.planner.assert_not_called()
        self.confirm.assert_not_called()
        self.installer.assert_not_called()
        self.run.assert_not_called()


class MonitorPlanningTests(unittest.TestCase):
    def test_inspection_detects_updates_without_writing(self):
        bindir = '/state/android-preview/bin'
        path = bindir + ':/usr/bin'
        env = {'PATH': path, 'PREVIEW_PROJECTS_DIR': '/projects', 'PREVIEW_MONITOR_DIR': '/state/build-monitor'}
        digest = hashlib.sha256((start.ROOT / 'build-tools/monitor').read_bytes()).hexdigest()
        for current_digest, shims, expected in ((digest, {'gradle': 'android-preview-build'}, False), ('old', {'gradle': 'android-preview-build'}, True), (digest, {}, True)):
            state = json.dumps({'digest': current_digest, 'shims': shims})
            def output(cmd, **kwargs):
                if cmd[-1] == 'printf %s "$PATH"':
                    return path
                if 'python3' in cmd:
                    return state
                return '/usr/bin/gradle' if cmd[-1] == 'gradle' else ''
            with self.subTest(digest=current_digest, shims=shims), patch.object(start, 'out', side_effect=output), patch.object(start, 'inspect', return_value={'Config': {'Env': [f'{k}={v}' for k,v in env.items()]}}), patch.object(start, 'run') as run:
                plan = start.wrapper_plan(['docker'], 'dev', '/state', '/projects')
                self.assertEqual(plan['install'], expected)
                self.assertEqual(plan['environment'], {})
                run.assert_not_called()


class MainConsentTests(unittest.TestCase):
    def test_conflicting_flags_rejected_before_docker_access(self):
        for flag in ('--keep-agent', '--preview-only', '--list-agents'):
            with self.subTest(flag=flag), patch.object(sys, 'argv', ['start.py', flag, '--accept-agent-changes']), patch.object(start, 'docker_command') as docker, patch('sys.stderr', io.StringIO()):
                with self.assertRaises(SystemExit) as exc:
                    start.main()
                self.assertEqual(exc.exception.code, 2)
                docker.assert_not_called()

    def test_refusal_stops_before_bridge_or_app_install(self):
        with ExitStack() as stack:
            root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
            (root / '.env').write_text('PREVIEW_BIND=127.0.0.1\n')
            stack.enter_context(redirect_stdout(io.StringIO()))
            agent = {'Name': '/dev', 'Config': {'Labels': {}}}
            preview = {'Name': '/preview', 'Config': {'Labels': {'com.docker.compose.project': 'review'}}, 'State': {'Health': {'Status': 'healthy'}}, 'NetworkSettings': {'Networks': {'review-net': {}}, 'Ports': {'6080/tcp': [{'HostIp': '127.0.0.1', 'HostPort': '6080'}], '5037/tcp': [{'HostIp': '127.0.0.1', 'HostPort': '5038'}]}}}
            config = {'services': {'android-preview': {'ports': [{'target': 6080, 'published': '6080', 'host_ip': '127.0.0.1'}, {'target': 5037, 'published': '5038', 'host_ip': '127.0.0.1'}]}}, 'networks': {'preview': {'name': 'review-net'}}}
            stack.enter_context(patch.object(start, 'ROOT', root))
            stack.enter_context(patch.object(start.os, 'chdir'))
            stack.enter_context(patch.dict(os.environ, {}, clear=True))
            stack.enter_context(patch.object(sys, 'argv', ['start.py']))
            for name, value in {'docker_command': ['docker'], 'containers': [agent, preview], 'local_agent': agent, 'agent_data': ('dev', '/state', '/projects', '/state/app'), 'find_preview': preview, 'compose_command': ['docker', 'compose'], 'discover_canvas_origins': 'http://localhost:8000', 'adb_ready': True, 'connect_agent': False}.items():
                stack.enter_context(patch.object(start, name, return_value=value))
            stack.enter_context(patch.object(start, 'out', side_effect=[json.dumps(config), '/usr/bin/adb']))
            run = stack.enter_context(patch.object(start, 'run'))
            start.main()
            run.assert_not_called()


if __name__ == '__main__':
    unittest.main()
