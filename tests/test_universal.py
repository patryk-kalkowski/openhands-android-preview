import importlib.util, json, os, subprocess, sys, tempfile, unittest, urllib.request, urllib.error
from pathlib import Path
from unittest.mock import patch
import test_build_tools
s=test_build_tools.s
ROOT=Path(__file__).resolve().parents[1]
# Import executable without relying on filename suffix.
from importlib.machinery import SourceFileLoader
loader=SourceFileLoader('monitor',str(ROOT/'build-tools/monitor'))
spec=importlib.util.spec_from_loader('monitor',loader); monitor=importlib.util.module_from_spec(spec);loader.exec_module(monitor)

class UniversalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        self.projects=self.root/'projects'; self.project=self.projects/'app';self.project.mkdir(parents=True)
        self.mon=self.root/'monitor'; self.env=dict(os.environ,PREVIEW_PROJECTS_DIR=str(self.projects),PREVIEW_MONITOR_DIR=str(self.mon))
    def tearDown(self): self.tmp.cleanup()
    def test_frameworks(self):
        from project_info import framework
        cases=[('pubspec.yaml','name: app','Flutter'),('build.gradle.kts','','Android / Gradle'),('package.json','{"dependencies":{"react-native":"*"}}','React Native'),('package.json','{"dependencies":{"expo":"*","react-native":"*"}}','Expo'),('capacitor.config.ts','','Ionic / Capacitor'),('app.csproj','<UseMaui>true</UseMaui>','.NET / MAUI'),('ProjectSettings/ProjectVersion.txt','2022','Unity')]
        for path,body,expected in cases:
            with self.subTest(expected=expected):
                f=self.project/path;f.parent.mkdir(parents=True,exist_ok=True);f.write_text(body);self.assertEqual(framework(self.project),expected);f.unlink()
    def test_commands(self):
        for cmd,op in [(['./gradlew',':app:assembleDebug'],'build'),(['gradle','testDebugUnitTest'],'test'),(['gradle','lintRelease'],'analyze'),(['npm','run','android'],'build'),(['npx','react-native','run-android'],'build'),(['npx','expo','run:android'],'build'),(['npm','run','lint'],'analyze'),(['dotnet','publish'],'build'),(['npm','install','android'],None),(['flutter','test'],'test')]:
            with self.subTest(cmd=cmd): self.assertEqual(monitor.classify(cmd)[0],op)
    def test_explicit_real_subprocess_success_failure(self):
        gradlew=self.project/'gradlew';gradlew.write_text('#!/bin/sh\necho build-output\nexit "${TEST_CODE:-0}"\n');gradlew.chmod(0o755)
        for code in (0,7):
            result=subprocess.run([sys.executable,str(ROOT/'build-tools/monitor'),'--','./gradlew','assembleDebug'],cwd=self.project,env=dict(self.env,TEST_CODE=str(code)),capture_output=True)
            self.assertEqual(result.returncode,code);self.assertIn(b'build-output',result.stdout)
        records=[json.loads(p.read_text()) for p in (self.mon/'records').glob('*.json')];self.assertEqual(len(records),2);self.assertEqual({r['status'] for r in records},{'success','failed'});self.assertEqual({r['build_system'] for r in records},{'Gradle'});self.assertTrue(all(r['duration_seconds']>=0 for r in records));self.assertTrue(all('build-output' in p.read_text() for p in (self.mon/'logs').glob('*.log')))
    def test_path_shim_and_nested_monitor(self):
        shim=self.root/'shim';shim.mkdir();real=self.root/'real';real.mkdir();(shim/'android-preview-build').write_bytes((ROOT/'build-tools/monitor').read_bytes());(shim/'android-preview-build').chmod(0o755);(shim/'npm').symlink_to('android-preview-build');(shim/'gradle').symlink_to('android-preview-build')
        for name,body in [('npm','gradle assembleDebug'),('gradle','echo gradle-output')]:
            p=real/name;p.write_text('#!/bin/sh\n'+body+'\n');p.chmod(0o755)
        result=subprocess.run(['npm','run','android'],cwd=self.project,env=dict(self.env,PATH=f'{shim}:{real}:'+self.env['PATH']),capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr);self.assertIn(b'gradle-output',result.stdout);self.assertEqual(len(list((self.mon/'records').glob('*.json'))),1)
    def test_generic_artifacts_and_symlinks(self):
        from project_info import artifact_paths
        for rel in ('app/build/outputs/apk/debug/app-debug.apk','android/app/build/outputs/bundle/release/app.aab','artifacts/another.apk','bin/Release/net8.0-android/publish/x.aab','node_modules/evil/build/outputs/hidden.apk'):
            f=self.project/rel;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(b'fake')
        (self.project/'artifacts/symlink.apk').symlink_to('/etc/passwd');self.assertEqual(len(list(artifact_paths(self.project))),4)

class HTTPUniversalTests(unittest.TestCase):
    setUp=test_build_tools.Tests.setUp
    tearDown=test_build_tools.Tests.tearDown
    get=test_build_tools.Tests.get
    error=test_build_tools.Tests.error
    def post(self,path,body,token=True,origin='http://canvas.example:8097'):
        h={'Origin':origin,'Content-Type':'application/json'}
        if token:h['Authorization']='Bearer '+'a'*40
        return urllib.request.urlopen(urllib.request.Request(self.url+path,data=json.dumps(body).encode(),headers=h),timeout=3)
    def test_multi_framework_artifacts_and_id(self):
        p=s.PROJECTS/'react';p.mkdir();(p/'package.json').write_text('{"dependencies":{"react-native":"*"}}')
        for rel,payload in [('android/app/build/outputs/apk/debug/app-debug.apk',b'one'),('android/other/build/outputs/apk/debug/app-debug.apk',b'two'),('android/app/build/outputs/bundle/release/app.aab',b'bundle')]:
            f=p/rel;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(payload)
        with self.get('/api/dashboard') as r: project=next(x for x in json.load(r)['projects'] if x['name']=='react')
        self.assertEqual(project['framework'],'React Native');self.assertEqual(len({x['id'] for x in project['artifacts']}),3);self.assertIsNone(project['latest_build'])
        for a in project['artifacts']:
            with self.get('/api/artifact?project=react&id='+a['id']) as r: self.assertEqual(r.read(),(p/a['path']).read_bytes())
    def test_reject_arbitrary_artifact_and_symlink_swap(self):
        self.error(404,'/api/artifact?project=sample-app&id='+'0'*32)
        self.apk.unlink();self.apk.symlink_to('/etc/passwd');self.error(404,'/api/artifact?project=sample-app&id='+s.artifact_id('build/app/outputs/flutter-apk/app-debug.apk'))
    def test_device_token_and_allowlist(self):
        self.server.device_enabled=True
        with patch.object(s.device,'install',return_value={'message':'APK installed'}) as install:
            data={'project':'sample-app','id':s.artifact_id('build/app/outputs/flutter-apk/app-debug.apk')}
            with self.post('/api/device/install',data) as r:self.assertEqual(json.load(r)['message'],'APK installed')
            with self.assertRaises(urllib.error.HTTPError) as e:self.post('/api/device/install',data,token=False)
            self.assertEqual(e.exception.code,401)
            self.server.allow_unauthenticated=True
            with self.assertRaises(urllib.error.HTTPError) as e:self.post('/api/device/install',data,token=False)
            self.assertEqual(e.exception.code,403);self.assertEqual(install.call_count,1)
    def test_device_removed_launch_and_reject_aab(self):
        self.server.device_enabled=True
        f=self.project/'artifacts/x.aab';f.parent.mkdir();f.write_bytes(b'bundle')
        for path,body,expected in [('/api/device/launch',{'package':'com.test.app'},404),('/api/device/install',{'project':'sample-app','id':s.artifact_id('artifacts/x.aab')},400)]:
            with self.assertRaises(urllib.error.HTTPError) as e:self.post(path,body)
            self.assertEqual(e.exception.code,expected)
    def test_device_status_mock(self):
        self.server.device_enabled=True
        with patch.object(s.device,'status',return_value={'ready':True,'foreground':'com.test.app','last_install':None}):
            with self.get('/api/device') as r:self.assertTrue(json.load(r)['ready'])
