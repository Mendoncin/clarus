import { u } from './public-id-fixtures.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { createApi, positiveId, parseRetryAfter } from '../../apps/web/static/web/js/api.js';

const message = (id, role) => ({ id: u(id), role, content: '<script>literal</script>', sources: [] });
const conversation = { id: u(7), assistant: { id: 3, name: 'Assistant' } };
const page = (results = [], count = results.length) => ({ count, results, next: 'https://untrusted.invalid/', previous: null });
const reply = (data, status = 200, retry = null) => ({ ok: status < 400, status, json: async () => data, headers: { get: () => retry } });

test('all operations use known relative URLs, correct methods, same-origin credentials and CSRF only for unsafe calls', async () => {
  const calls = [];
  const responses = [
    { id: 2, institution: { id: 1 } }, page([{ id: 3, name: 'A', is_active: true }]),
    page([conversation]), conversation, page([message(1, 'user')]),
    { status: 'answered', user_message: message(1, 'user'), assistant_message: message(2, 'assistant') },
  ];
  const api = createApi({ csrfToken: 'csrf-only', fetchImpl: async (url, options) => { calls.push([url, options]); return reply(responses.shift()); } });
  for (const result of [await api.getMe(), await api.listAssistants(2, 100), await api.listConversations(3, 2, 20), await api.createConversation(3), await api.getMessages(u(7), 3), await api.sendMessage(u(7), '  exact\n ')]) assert.equal(result.ok, true);
  assert.deepEqual(calls.map(([url]) => url), ['/api/me/', '/api/assistants/?page=2&page_size=100', '/api/conversations/?page=2&page_size=20&assistant=3', '/api/conversations/', `/api/conversations/${u(7)}/messages/?page=3&page_size=100`, `/api/conversations/${u(7)}/messages/`]);
  for (const [, options] of calls) {
    assert.equal(options.credentials, 'same-origin');
    assert.equal(options.headers.Authorization, undefined);
    if (options.method === 'POST') assert.equal(options.headers['X-CSRFToken'], 'csrf-only');
    else assert.equal(options.headers['X-CSRFToken'], undefined);
  }
  assert.equal(calls[3][1].method, 'POST');
  assert.deepEqual(JSON.parse(calls[3][1].body), { assistant: 3 });
  assert.deepEqual(JSON.parse(calls[5][1].body), { content: '  exact\n ' });
});

test('pagination never follows supplied next URLs and bounds untrusted inputs', async () => {
  const urls = [];
  const api = createApi({ fetchImpl: async (url) => { urls.push(url); return reply(page()); } });
  await api.listAssistants(-1, 1000);
  await api.listConversations(null, 'https://bad.invalid', 20);
  assert.deepEqual(urls, ['/api/assistants/?page=1&page_size=100', '/api/conversations/?page=1&page_size=20']);
  assert.throws(() => api.getMessages('https://bad.invalid'), TypeError);
  for (const id of ['', '0', '-1', '1.5', 'Infinity', '9007199254740992', '//evil']) assert.equal(positiveId(id), null);
  assert.equal(positiveId('12'), 12);
});

for (const [status, kind] of [[400, 'validation'], [401, 'authentication'], [403, 'forbidden'], [404, 'unavailable'], [409, 'inactive'], [429, 'throttled'], [500, 'technical'], [502, 'technical'], [503, 'technical']]) {
  test(`${status} is normalized without raw error content`, async () => {
    const api = createApi({ fetchImpl: async () => reply({ detail: 'provider-private-marker', code: 'private-code' }, status, '45') });
    const result = await api.sendMessage(u(7), 'question');
    assert.deepEqual(result, { ok: false, kind, status, code: null, retryAfter: 45, ...(status === 403 ? { unsafe: true } : {}) });
    assert.equal(JSON.stringify(result).includes('provider-private-marker'), false);
  });
}

test('stable domain code survives but arbitrary details do not', async () => {
  const api = createApi({ fetchImpl: async () => reply({ detail: 'private', code: 'assistant_inactive' }, 409) });
  assert.equal((await api.createConversation(3)).code, 'assistant_inactive');
});

test('Retry-After accepts seconds and HTTP dates', () => {
  assert.equal(parseRetryAfter('8'), 8);
  assert.equal(parseRetryAfter('Thu, 01 Jan 1970 00:01:00 GMT', 0), 60);
  assert.equal(parseRetryAfter('bad'), null);
});

test('network failures are uncertain and never retried', async () => {
  let calls = 0;
  const api = createApi({ fetchImpl: async () => { calls += 1; throw Error('private network error'); } });
  assert.equal((await api.sendMessage(u(1), 'q')).kind, 'network');
  assert.equal(calls, 1);
});

test('timeout aborts and clears timer without retry', async () => {
  let fire;
  let cleared = false;
  let calls = 0;
  const api = createApi({ setTimer: (callback) => { fire = callback; return 1; }, clearTimer: () => { cleared = true; }, fetchImpl: async (_, { signal }) => { calls += 1; return new Promise((_, reject) => signal.addEventListener('abort', () => reject(Error('aborted')))); } });
  const result = api.sendMessage(u(1), 'q');
  fire();
  assert.equal((await result).kind, 'timeout');
  assert.equal(cleared, true);
  assert.equal(calls, 1);
});

test('malformed success JSON and unexpected shapes become uncertain failures', async () => {
  for (const response of [reply({ unexpected: true }), { ...reply(null), json: async () => { throw Error('HTML'); } }]) {
    const api = createApi({ fetchImpl: async () => response });
    assert.equal((await api.sendMessage(u(1), 'q')).kind, 'unexpected');
  }
});

test('insufficient context is a normal successful turn', async () => {
  const api = createApi({ fetchImpl: async () => reply({ status: 'insufficient_context', user_message: message(1, 'user'), assistant_message: message(2, 'assistant') }, 201) });
  assert.equal((await api.sendMessage(u(1), 'q')).ok, true);
});
