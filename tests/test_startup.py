import importlib.util
import sys
import unittest
from unittest.mock import patch
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from start import default_bind, canvas_origins, discover_canvas_origins, canvas_http_ready, compose_bindings, original_default_network, private_ipv4, adb_ready, agent_candidates, local_agent, describe_agent

class StartupTests(unittest.TestCase):
    def test_detect_private_bind_and_origin(self):
        info={'NetworkSettings':{'Ports':{'8000/tcp':[{'HostIp':'192.168.10.20','HostPort':'8097'}]}}}
        self.assertEqual(default_bind(info),'192.168.10.20')
        self.assertEqual(canvas_origins(info,'192.168.10.20'),'http://192.168.10.20:8097')
        self.assertEqual(canvas_origins(info,'192.168.10.20','http://a:8095,http://a:8097'),'http://a:8095,http://a:8097')
    def test_wildcard_does_not_infer_public_exposure(self):
        info={'NetworkSettings':{'Ports':{'8000/tcp':[{'HostIp':'0.0.0.0','HostPort':'8000'}]}}}
        self.assertEqual(default_bind(info),'127.0.0.1')
        self.assertEqual(canvas_origins(info,'127.0.0.1'),'http://127.0.0.1:8000,http://localhost:8000')
        for x in ('0.0.0.0','8.8.8.8','100.64.0.1','::1'):
            self.assertFalse(private_ipv4(x))
    def test_ports_from_compose(self):
        c={'services':{'android-preview':{'ports':[{'target':6080,'published':'16080','host_ip':'192.168.10.20'},{'target':5037,'published':'15038','host_ip':'127.0.0.1'}]}}}
        self.assertEqual(compose_bindings(c,6080),('192.168.10.20',16080))
        self.assertEqual(compose_bindings(c,5037),('127.0.0.1',15038))
    def test_preferred_gateway(self):
        config={'networks':{'main':{'name':'development_default'},'preview':{'name':'preview-test-net'}},'services':{'agent':{'networks':{'main':{'ipv4_address':'172.20.0.3','gw_priority':100},'preview':{'gw_priority':0}}}}}
        info={'NetworkSettings':{'Networks':{}}}
        self.assertEqual(original_default_network(info,config,'agent'),'main')
    def test_adb_multiple_shared_networks(self):
        agent={'Config':{'Env':['ADB_SERVER_SOCKET=tcp:android-preview:5037']},'NetworkSettings':{'Networks':{'new':{},'old':{}}}}
        preview={'NetworkSettings':{'Networks':{'new':{'IPAddress':'192.168.32.2'},'old':{'IPAddress':'172.20.0.5'}}}}
        with patch('start.inspect',return_value=agent), patch('start.out',side_effect=['172.20.0.5 192.168.32.2','1']):
            self.assertTrue(adb_ready(['docker'],'agent','new',preview))
        with patch('start.inspect',return_value=agent), patch('start.out',return_value='172.20.0.99'):
            self.assertFalse(adb_ready(['docker'],'agent','new',preview))
    def test_only_selected_canvas_origin(self):
        a={'Name':'/custom-dev','NetworkSettings':{'Ports':{'8000/tcp':[{'HostIp':'192.168.10.22','HostPort':'8077'}]}}}
        self.assertEqual(canvas_origins(a,'192.168.10.22'),'http://192.168.10.22:8077')
    @staticmethod
    def backend(name, image='ghcr.io/openhands/agent-canvas:latest', port='8088', running=True):
        return {'Name':'/'+name,'Config':{'Image':image,'Labels':{}},'State':{'Running':running},
                'Mounts':[{'Destination':'/projects'}], 'NetworkSettings':{'Ports':{'8000/tcp':[{'HostIp':'127.0.0.1','HostPort':port}]}}}
    def test_single_arbitrary_container_name(self):
        a=self.backend('android-mobile-dev')
        self.assertIs(local_agent(['docker'],[a],interactive=False),a)
        self.assertIn('127.0.0.1:8088',describe_agent(a))
    def test_no_candidates_standalone(self):
        unrelated=self.backend('db','postgres:16')
        self.assertIsNone(local_agent(['docker'],[unrelated],interactive=False))
    def test_multiple_candidates_no_special_name_preference(self):
        a=self.backend('first-dev'); b=self.backend('openhands-flutter',port='8097')
        self.assertIs(local_agent(['docker'],[b,a],interactive=True,read=lambda _: '1'),a)
        self.assertIs(local_agent(['docker'],[a,b],interactive=True,read=lambda _: '2'),b)
    def test_multiple_noninteractive_refuses_to_guess(self):
        with self.assertRaisesRegex(RuntimeError,'Several backends'):
            local_agent(['docker'],[self.backend('a'),self.backend('b')],interactive=False)
    def test_manual_selection_standalone_and_invalid_input(self):
        choices=iter(['no','99','0'])
        self.assertIsNone(local_agent(['docker'],[self.backend('a'),self.backend('b')],interactive=True,read=lambda _:next(choices)))
    def test_selection_cancelled(self):
        with self.assertRaisesRegex(RuntimeError,'cancelled'):
            local_agent(['docker'],[self.backend('a'),self.backend('b')],interactive=True,read=lambda _: (_ for _ in ()).throw(EOFError()))
    def test_exclude_helpers_and_stopped(self):
        a=self.backend('backend')
        self.assertEqual(agent_candidates([self.backend('openhands-runtime','ghcr.io/openhands/runtime:latest'), self.backend('openhands-android','budtmo/docker-android:emulator_14.0'),self.backend('openhands-adb-proxy','alpine/socat:latest'),self.backend('openhands-maestro','my-maestro:latest'),self.backend('stopped',running=False),a]),[a])
    def test_explicit_custom_image(self):
        a=self.backend('custom','my-company/internal:latest')
        with patch('start.inspect',return_value=a) as inspect_mock:
            self.assertIs(local_agent(['docker'],[],'custom',interactive=False),a)
            inspect_mock.assert_called_once_with(['docker'],'custom')
        a['State']['Running']=False
        with patch('start.inspect',return_value=a), self.assertRaisesRegex(RuntimeError,'not running'):
            local_agent(['docker'],[],'custom',interactive=False)
    def test_custom_internal_canvas_port(self):
        a=self.backend('other')
        a['NetworkSettings']['Ports']['9000/tcp']=a['NetworkSettings']['Ports'].pop('8000/tcp')
        with patch.dict('os.environ',{'OH_CANVAS_PORT':'9000'}):
            self.assertIn('127.0.0.1:8088',describe_agent(a))
            self.assertEqual(canvas_origins(a,'127.0.0.1'),'http://127.0.0.1:8088,http://localhost:8088')
    def test_separate_canvas_frontend(self):
        agent=self.backend('dev','custom/openhands:latest',port='8097')
        ui=self.backend('ui',port='8095')
        self.assertEqual(discover_canvas_origins(agent,[agent,ui],'127.0.0.1',probe=lambda origin:origin.endswith(':8095')), 'http://127.0.0.1:8095,http://localhost:8095')
    def test_combined_canvas_preferred(self):
        agent=self.backend('dev',port='8097');ui=self.backend('ui',port='8095')
        self.assertEqual(discover_canvas_origins(agent,[agent,ui],'127.0.0.1',probe=lambda _:True),'http://127.0.0.1:8097,http://localhost:8097')
    def test_ambiguous_or_missing_frontend_requires_explicit(self):
        agent=self.backend('dev',port='8097');a=self.backend('ui1',port='8095');b=self.backend('ui2',port='8096')
        with self.assertRaisesRegex(RuntimeError,'Several Canvas frontends'):
            discover_canvas_origins(agent,[a,b,agent],'127.0.0.1',probe=lambda o:not o.endswith(':8097'))
        with self.assertRaisesRegex(RuntimeError,'No local HTML'):
            discover_canvas_origins(agent,[agent],'127.0.0.1',probe=lambda _:False)
        self.assertEqual(discover_canvas_origins(agent,[],'127.0.0.1','https://canvas.example',probe=lambda _:self.fail('Unexpected probe')),'https://canvas.example')
    def test_recreate_failure_restores_old_files(self):
        import tempfile
        from start import recreate_checked
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); env=root/'.env'; override=root/'compose.android-preview.yaml'
            env.write_text('new'); override.write_text('new')
            with patch('start.run') as run_mock:
                with self.assertRaisesRegex(RuntimeError,'previous Compose files restored'):
                    recreate_checked(['up'],root,lambda:False,{env:b'old',override:None},['rollback'])
                self.assertEqual(env.read_bytes(),b'old')
                self.assertEqual(env.stat().st_mode & 0o777,0o600)
                self.assertFalse(override.exists())
                self.assertEqual([x.args[0] for x in run_mock.call_args_list],[['up'],['rollback']])
    def test_recreate_success_does_not_rollback(self):
        from start import recreate_checked
        with patch('start.run') as run_mock:
            recreate_checked(['up'],ROOT,lambda:True,{},['rollback'])
            run_mock.assert_called_once_with(['up'],cwd=ROOT)
    def test_failed_rollback_is_reported(self):
        import subprocess
        from start import recreate_checked
        with patch('start.run',side_effect=subprocess.CalledProcessError(1,['docker'])):
            with self.assertRaisesRegex(RuntimeError,'service rollback failed'):
                recreate_checked(['up'],ROOT,lambda:True,{},['rollback'])
    def test_bridge_rejects_wildcard_even_with_token(self):
        import os, subprocess
        env=dict(os.environ,OH_CONTAINER='sample',CANVAS_ORIGINS='http://localhost:8000',TOOLS_BIND='0.0.0.0',BUILD_TOOLS_ALLOW_UNAUTHENTICATED='0')
        result=subprocess.run(['bash','build-tools/install.sh'],cwd=ROOT,env=env,capture_output=True,text=True)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('explicit private IPv4 bind',result.stderr)
    def test_removed_launch_ui(self):
        src=(ROOT/'app/extension.js').read_text()
        self.assertNotIn('data-device-launch',src)
        self.assertNotIn('data-device-package',src)
        self.assertIn('data-install-apk',src)
    def test_app_no_legacy_preview_card_and_auth_prompt(self):
        src=(ROOT/'app/extension.js').read_text()
        self.assertNotIn(' Preview status</div>',src)
        self.assertIn('const localPreviewPort = 6080;',src)
        self.assertIn('const localBuildTools = {port:6081, anonymous:false};',src)
        self.assertIn('else if (!saved?.disconnected) { buildForm.hidden=false;',src)
        self.assertIn('build-tools:v3:',src)

if __name__=='__main__': unittest.main()
