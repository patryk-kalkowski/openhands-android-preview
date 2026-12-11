import importlib.util, json, os, tempfile, threading, unittest, urllib.request, urllib.error
from pathlib import Path
from http.server import ThreadingHTTPServer

spec=importlib.util.spec_from_file_location('server',Path(__file__).parents[1]/'build-tools/server.py')
s=importlib.util.module_from_spec(spec); spec.loader.exec_module(s)

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); root=Path(self.tmp.name)
        s.PROJECTS=root/'projects'; s.MONITOR=root/'monitor'
        self.project=s.PROJECTS/'sample-app'; self.project.mkdir(parents=True)
        (self.project/'pubspec.yaml').write_text('name: sample_app\n')
        self.apk=self.project/'build/app/outputs/flutter-apk/app-debug.apk'; self.apk.parent.mkdir(parents=True); self.apk.write_bytes(b'APK\x00')
        (s.MONITOR/'records').mkdir(parents=True); (s.MONITOR/'logs').mkdir()
        self.rid='a'*32
        (s.MONITOR/'records'/f'{self.rid}.json').write_text(json.dumps({'project':'sample-app','operation':'build','status':'success','duration_seconds':13.2,'build_type':'debug','started_at':'2026-12-10T09:00:00+00:00'}))
        (s.MONITOR/'logs'/f'{self.rid}.log').write_text('Build success\n')
        self.server=ThreadingHTTPServer(('127.0.0.1',0),s.Handler); self.server.token='a'*40; self.server.origins={'http://canvas.example:8097'}
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True); self.thread.start()
        self.url=f'http://127.0.0.1:{self.server.server_port}'
    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(); self.tmp.cleanup()
    def get(self,path,token=True,origin='http://canvas.example:8097'):
        h={'Origin':origin};
        if token: h['Authorization']='Bearer '+'a'*40
        return urllib.request.urlopen(urllib.request.Request(self.url+path,headers=h),timeout=3)
    def error(self,code,path,**kw):
        with self.assertRaises(urllib.error.HTTPError) as ctx: self.get(path,**kw)
        self.assertEqual(ctx.exception.code,code)
    def test_dashboard(self):
        with self.get('/api/dashboard') as r:
            data=json.load(r); self.assertEqual(r.headers['Access-Control-Allow-Origin'],'http://canvas.example:8097')
        p=data['projects'][0]; self.assertEqual(p['latest_build']['duration_seconds'],13.2); self.assertEqual(p['artifacts'][0]['name'],'app-debug.apk'); self.assertTrue(p['latest_build']['log_available'])
    def test_apk(self):
        with self.get('/api/apk?project=sample-app&name=app-debug.apk') as r: self.assertEqual(r.read(),b'APK\x00')
    def test_log(self):
        with self.get('/api/log?id='+self.rid) as r: self.assertEqual(r.read(),b'Build success\n')
    def test_token(self): self.error(401,'/api/dashboard',token=False)
    def test_anonymous_mode(self):
        self.server.allow_unauthenticated=True
        with self.get('/api/dashboard',token=False) as r: self.assertEqual(len(json.load(r)['projects']),1)
        with self.get('/api/apk?project=sample-app&name=app-debug.apk',token=False) as r: self.assertEqual(r.read(),b'APK\x00')
        with self.get('/api/log?id='+self.rid,token=False) as r: self.assertEqual(r.read(),b'Build success\n')
        self.error(403,'/api/dashboard',token=False,origin='http://evil.example')
        self.error(404,'/api/apk?project=..&name=app-debug.apk',token=False)
    def test_origin(self): self.error(403,'/api/dashboard',origin='http://evil.example')
    def test_traversal(self): self.error(404,'/api/apk?project=..&name=app-debug.apk'); self.error(404,'/api/log?id=../../etc/passwd')
    def test_symlink(self):
        self.apk.unlink(); self.apk.symlink_to('/etc/passwd'); self.error(404,'/api/apk?project=sample-app&name=app-debug.apk')
    def test_unknown(self): self.error(404,'/api/log?id='+'b'*32)
    def test_preflight(self):
        req=urllib.request.Request(self.url+'/api/dashboard',method='OPTIONS',headers={'Origin':'http://canvas.example:8097','Access-Control-Request-Headers':'authorization'})
        with urllib.request.urlopen(req,timeout=3) as r: self.assertEqual(r.status,204); self.assertIn('Authorization',r.headers['Access-Control-Allow-Headers'])

if __name__=='__main__': unittest.main()
