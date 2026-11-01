import test from 'node:test';
import assert from 'node:assert/strict';
import {createPanelApi, errorMessage} from '../../apps/web/static/web/js/panel/api.js';
const reply = (data = {}, status = 200) => ({ok: status < 400, status, json: async () => data, blob: async () => new Blob(['test'])});

test('panel operations use approved relative endpoints, session credentials, JSON and CSRF', async () => {
  const calls = [];
  const api = createPanelApi({csrfToken: 'csrf', fetchImpl: async (...args) => { calls.push(args); return reply(); }});
  await api.me(); await api.summary(); await api.documents({page: 2, status: 'pending', assistant: 7});
  await api.createDocument({name: 'N', assistant: 7}); await api.deleteDocument(3); await api.process(3);
  await api.assistants({page: 1, size: 100}); await api.saveAssistant(7, {system_prompt: '  preserve\n  '});
  await api.users({page: 3}); await api.createUser({email: 'member@example.com'}); await api.saveUser(9, {role: 'member'}); await api.invite(9);
  await api.feedback({rating: 'negative', assistant: 7, page: 2});
  assert.deepEqual(calls.map(c => c[0]), ['/api/me/', '/api/institution/summary/', '/api/documents/?page=2&page_size=20&status=pending&assistant=7', '/api/documents/', '/api/documents/3/', '/api/documents/3/process/', '/api/assistants/?page=1&page_size=100', '/api/assistants/7/', '/api/institution/users/?page=3&page_size=20', '/api/institution/users/', '/api/institution/users/9/', '/api/institution/users/9/invite/', '/api/feedback/?page=2&page_size=20&assistant=7&rating=negative']);
  for (const [, options] of calls) {
    assert.equal(options.credentials, 'same-origin');
    assert.equal(options.headers.Authorization, undefined);
    assert.equal(options.headers['X-CSRFToken'], options.method === 'GET' ? undefined : 'csrf');
  }
  assert.deepEqual(calls.slice(3, 6).map(c => c[1].method), ['POST', 'DELETE', 'POST']);
  assert.equal(JSON.parse(calls[7][1].body).system_prompt, '  preserve\n  ');
});

test('multipart uploads retain browser boundaries and downloads use authorized file endpoint', async () => {
  const calls = [];
  const api = createPanelApi({csrfToken: 'csrf', fetchImpl: async (...args) => {calls.push(args); return reply();}});
  await api.upload(3, new File(['content'], 'safe.txt', {type: 'text/plain'}));
  const result = await api.download(3);
  assert.equal(result.ok, true); assert.ok(result.data instanceof Blob);
  const options = calls[0][1]; assert.ok(options.body instanceof FormData);
  assert.equal(options.body.get('file').name, 'safe.txt');
  assert.equal(options.headers['Content-Type'], undefined); assert.equal(options.headers['X-CSRFToken'], 'csrf');
  assert.equal(calls[1][0], '/api/documents/3/file/'); assert.equal(calls[1][1].method, 'GET');
});

for (const status of [400, 401, 403, 404, 409, 429, 500, 502, 503]) test(`panel safely normalizes ${status}, never reflecting provider details`, async () => {
  const api = createPanelApi({fetchImpl: async () => reply({detail: '<script>SMTP secret traceback</script>', password: 'secret', email: ['arbitrary provider detail'], code: 'unknown'}, status)});
  const result = await api.createUser({email: 'x@example.com'});
  assert.equal(result.ok, false); assert.equal(result.status, status); assert.equal(result.code, null);
  assert.deepEqual(result.fields, ['email']); assert.equal(result.uncertain, status >= 500);
  assert.doesNotMatch(errorMessage(result), /SMTP|traceback|script|provider|secret/);
});

test('HTML errors, network failure and timeout never retry mutations', async () => {
  let calls = 0;
  const network = createPanelApi({fetchImpl: async () => {calls++; throw Error('raw details');}});
  const failure = await network.process(2); assert.equal(failure.uncertain, true); assert.equal(calls, 1);
  const html = createPanelApi({fetchImpl: async () => ({ok: false, status: 502, json: async () => {throw Error('<html>stack');}})});
  assert.doesNotMatch(errorMessage(await html.process(2)), /html|stack/);
  let timeout;
  const api = createPanelApi({setTimer: callback => {timeout = callback; return 1;}, clearTimer: () => {}, fetchImpl: async (url, options) => new Promise((resolve, reject) => { options.signal.addEventListener('abort', () => reject(Error('abort'))); timeout(); })});
  assert.equal((await api.createDocument({name:'N'})).kind, 'timeout');
});

test('pagination is bounded, IDs validated and foreign next URLs are not followed', async () => {
  const calls = [];
  const api = createPanelApi({fetchImpl: async url => {calls.push(url); return reply({next:'https://evil.example'});}});
  await api.documents({page: -2, size: 10000});
  assert.equal(calls[0], '/api/documents/?page=1&page_size=100');
  assert.throws(() => api.invite('https://evil.example'), TypeError);
  assert.throws(() => api.documents({assistant: '9'.repeat(80)}), TypeError);
  const result = {status:409, code:'last_institution_admin'};
  assert.match(errorMessage(result), /senha definida/);
});
