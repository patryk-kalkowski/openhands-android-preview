import { test } from 'node:test';
import assert from 'node:assert/strict';
import { previewUrl, activate } from '../app/extension.js';
const origin = 'http://localhost:8095';
test('adds noVNC defaults without changing host or port', () => {
  const u = previewUrl('http://localhost:6080/', origin);
  assert.equal(u.pathname, '/vnc.html');
  assert.equal(u.port, '6080');
  for (const [k,v] of Object.entries({autoconnect:'true',resize:'scale',reconnect:'true'})) assert.equal(u.searchParams.get(k),v);
});
test('preserves reverse proxy URL and websocket path', () => {
  const u = previewUrl('https://preview.example.org/android/vnc.html?path=android/websockify', origin);
  assert.equal(u.pathname, '/android/vnc.html');
  assert.equal(u.searchParams.get('path'), 'android/websockify');
});
test('rejects unsafe URLs and credentials', () => {
  for (const url of ['javascript:alert(1)', 'file:///etc/passwd', 'http://user:pass@localhost:6080/', 'http://localhost:6080/?password=secret', origin]) assert.throws(() => previewUrl(url, origin));
});
test('registers the manifest page using API 1', () => {
  let page;
  const cleanup = () => {};
  assert.equal(activate({apiVersion:'1', registerPage(id, mount) {page=id; assert.equal(typeof mount,'function'); return cleanup;}}),cleanup);
  assert.equal(page,'preview');
  assert.throws(() => activate({apiVersion:'2'}));
});
