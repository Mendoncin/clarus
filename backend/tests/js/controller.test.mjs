import { u } from './public-id-fixtures.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { createController } from '../../apps/web/static/web/js/controller.js';
import { createApi } from '../../apps/web/static/web/js/api.js';
import { createState, selectView } from '../../apps/web/static/web/js/state.js';

const question = '  pergunta original\n ';
const message = (id, role = 'user') => ({ id: u(id), role, content: role === 'user' ? question : 'Resposta', sources: role === 'user' ? [] : [{ document_id: 9, document_name: 'Fonte original' }] });
const conversation = (id = 7) => ({ id: u(id), assistant: { id: 3, name: 'Assistente' } });
const page = (results = [], count = results.length) => ({ ok: true, data: { count, results, next: 'https://evil.example/page' } });
const turn = { ok: true, data: { status: 'answered', user_message: message(1), assistant_message: message(2, 'assistant') } };
const deferred = () => { let resolve; const promise = new Promise((r) => { resolve = r; }); return { promise, resolve }; };
function harness(overrides = {}, conversationId = u(7)) {
  const state = createState();
  state.ready = true;
  state.assistants = [{ id: 3, name: 'A', is_active: true }, { id: 4, name: 'B', is_active: true }];
  selectView(state, 3, conversationId);
  state.conversations = [conversation()];
  const effects = { draft: question, urls: [], logins: [], renders: [], param: null };
  const calls = [];
  const serverHistory = new Map([[u(7), [message(70)]]]);
  const methods = {
    getMe: async () => ({ ok: true, data: { id: 1, institution: { id: 1 } } }),
    listAssistants: async () => page(state.assistants),
    listConversations: async () => page([conversation(), conversation(8)]),
    createConversation: async () => ({ ok: true, data: conversation(8) }),
    getMessages: async (id) => page(serverHistory.get(id) ?? []),
    sendMessage: async (id) => { serverHistory.set(id, [turn.data.user_message, turn.data.assistant_message]); return turn; },
    ...overrides,
  };
  const api = Object.fromEntries(Object.entries(methods).map(([method, fn]) => [method, async (...args) => { calls.push([method, ...args]); return fn(...args); }]));
  const controller = createController({ state, api, ui: {
    render: (s) => effects.renders.push({ id: s.conversationId, messageIds: s.messages.map((m) => m.id), error: s.error, creationUncertain: s.creationUncertain }),
    getDraft: () => effects.draft,
    setDraft: (value) => { effects.draft = value; },
    focusDraft: () => {},
    syncUrl: (id, replace) => effects.urls.push([id, replace]),
    login: (next) => effects.logins.push(next),
    getConversationParam: () => effects.param,
  } });
  return { controller, state, effects, calls, serverHistory, count: (name) => calls.filter(([method]) => method === name).length };
}

for (const outcome of [{ kind: 'network' }, { kind: 'timeout' }, ...[500, 502, 503].map((status) => ({ kind: 'technical', status })), { kind: 'unexpected', status: 201 }]) {
  test(`uncertain send ${outcome.kind}/${outcome.status ?? 0} never repeats POST and reloads authoritative history (J7)`, async () => {
    const h = harness({ sendMessage: async () => ({ ok: false, ...outcome }), getMessages: async () => page([message(1)]) });
    await h.controller.submit();
    assert.equal(h.count('sendMessage'), 1);
    assert.equal(h.count('createConversation'), 0);
    assert.equal(h.count('getMessages'), 1);
    assert.equal(h.effects.draft, question);
    assert.equal(h.state.uncertain, true);
    assert.match(h.state.error, /Verifique o histórico antes de reenviar/);
    assert.deepEqual(h.state.messages.map((m) => m.id), [u(1)]);
    assert.equal(h.state.pending, null);
    assert.equal(h.state.sending, false);
  });
}

test('failed uncertainty recovery exposes reload state without replaying a POST', async () => {
  const h = harness({ sendMessage: async () => ({ ok: false, kind: 'network' }), getMessages: async () => ({ ok: false, kind: 'network' }) });
  await h.controller.submit();
  assert.match(h.state.error, /Não foi possível recarregar o histórico/);
  assert.equal(h.state.conversationId, u(7));
  assert.equal(h.state.uncertain, true);
  await h.controller.reloadHistory();
  assert.equal(h.count('sendMessage'), 1);
  assert.equal(h.count('getMessages'), 2);
});

for (const [count, expectedPages, firstId, olderPage] of [[20, [1], 1, 0], [100, [1], 1, 0], [101, [1, 2], 1, 0], [200, [1, 2], 101, 1], [201, [1, 3, 2], 101, 1], [250, [1, 3, 2], 101, 1]]) {
  test(`initial history ${count} loads newest page and bounded recent context (J8)`, async () => {
    const h = harness({ getMessages: async (id, number, size) => {
      assert.equal(id, u(7)); assert.equal(size, 100);
      return page(Array.from({ length: Math.min(100, Math.max(0, count - (number - 1) * 100)) }, (_, i) => message((number - 1) * 100 + i + 1)), count);
    } });
    await h.controller.loadHistory();
    assert.deepEqual(h.calls.filter(([name]) => name === 'getMessages').map(([, , number]) => number), expectedPages);
    assert.deepEqual(h.state.messages.map((m) => m.id), Array.from({ length: count - firstId + 1 }, (_, i) => firstId + i).map(u));
    assert.equal(h.state.olderPage, olderPage);
    assert.equal(new Set(h.state.messages.map((m) => m.id)).size, h.state.messages.length);
    if (olderPage) {
      await h.controller.loadOlder();
      assert.deepEqual(h.state.messages.map((m) => m.id), Array.from({ length: count }, (_, i) => i + 1).map(u));
      assert.equal(h.state.olderPage, 0);
    }
  });
}

test('overlapping recent pages deduplicate IDs without skipping older history', async () => {
  const h = harness({ getMessages: async (_, number) => {
    const start = (number - 1) * 100 + 1;
    const end = number === 2 ? 201 : Math.min(number * 100, 201);
    return page(Array.from({ length: end - start + 1 }, (_, i) => message(start + i)), 201);
  } });
  await h.controller.loadHistory();
  assert.deepEqual(h.state.messages.map((m) => m.id), Array.from({ length: 101 }, (_, i) => i + 101).map(u));
  assert.equal(h.state.olderPage, 1);
});

test('controller pagination uses known relative routes despite hostile next URLs (J4)', async () => {
  const urls = [];
  const fetchImpl = async (url) => {
    assert.equal(typeof url, 'string');
    assert.ok(url.startsWith('/api/'), `Untrusted request: ${url}`);
    urls.push(url);
    const parsed = new URL(url, 'http://local.test');
    const number = Number(parsed.searchParams.get('page') ?? 1);
    let data;
    if (parsed.pathname === '/api/me/') data = { id: 1, institution: { id: 1 } };
    else if (parsed.pathname === '/api/assistants/') data = { count: 101, results: Array.from({ length: number === 1 ? 100 : 1 }, (_, i) => ({ id: (number - 1) * 100 + i + 1, name: 'A', is_active: true })) };
    else if (parsed.pathname === '/api/conversations/') data = { count: 21, results: Array.from({ length: number === 1 ? 20 : 1 }, (_, i) => conversation((number - 1) * 20 + i + 1)) };
    else if (parsed.pathname === `/api/conversations/${u(21)}/messages/`) data = { count: 201, results: Array.from({ length: number === 3 ? 1 : 100 }, (_, i) => message((number - 1) * 100 + i + 1)) };
    else throw Error(`Unexpected request: ${url}`);
    return { ok: true, status: 200, headers: { get: () => null }, json: async () => ({ ...data, next: 'https://evil.example/steal', previous: 'https://evil.example/previous' }) };
  };
  const h = harness(createApi({ fetchImpl }));
  const previousFetch = globalThis.fetch;
  globalThis.fetch = fetchImpl; // A mutant using raw fetch must fail offline, not contact a remote host.
  try {
    await h.controller.boot();
    await h.controller.loadConversations();
    await h.controller.openConversation(u(21));
  } finally { globalThis.fetch = previousFetch; }
  assert.ok(urls.includes('/api/assistants/?page=2&page_size=100'));
  assert.ok(urls.includes('/api/conversations/?page=2&page_size=20'));
  assert.ok(urls.includes(`/api/conversations/${u(21)}/messages/?page=3&page_size=100`));
  assert.equal(urls.some((url) => url.includes('evil.example')), false);
  assert.equal(h.state.messages.at(-1).id, u(201));
});

for (const navigation of ['conversation', 'new draft', 'assistant', 'popstate']) {
  test(`first send continues exactly once to its created ID after ${navigation} navigation`, async () => {
    const creating = deferred();
    const h = harness({ createConversation: () => creating.promise }, null);
    const sending = h.controller.submit();
    assert.equal(h.state.sending, true);
    assert.equal(h.count('createConversation'), 1);
    assert.equal(h.count('sendMessage'), 0);
    if (navigation === 'conversation') await h.controller.openConversation(u(7));
    else if (navigation === 'popstate') { h.effects.param = u(7); await h.controller.restoreLocation(); }
    else await h.controller.draft(navigation === 'assistant' ? 4 : 3);
    const visibleId = h.state.conversationId;
    const visibleMessages = [...h.state.messages];
    const urlsBeforeResolution = h.effects.urls.length;
    creating.resolve({ ok: true, data: conversation(8) });
    await sending;
    assert.equal(h.count('createConversation'), 1);
    assert.equal(h.count('sendMessage'), 1);
    assert.deepEqual(h.calls.find(([name]) => name === 'sendMessage'), ['sendMessage', u(8), question]);
    assert.deepEqual(h.calls.find(([name]) => name === 'createConversation'), ['createConversation', 3]);
    assert.equal(h.state.conversationId, visibleId);
    assert.deepEqual(h.state.messages, visibleMessages);
    assert.equal(h.effects.urls.length, urlsBeforeResolution);
    assert.match(h.state.operationNotice, /outra conversa/);
    assert.equal(h.state.lastOperation.context.content, question);
    assert.equal(h.state.lastOperation.conversationId, u(8));
    assert.equal(h.state.sending, false);
    await h.controller.recoverOperation();
    assert.equal(h.state.conversationId, u(8));
    assert.deepEqual(h.state.messages.map((m) => m.id), [u(1), u(2)]);
    assert.equal(h.count('sendMessage'), 1);
  });
}

test('failure after confirmed creation preserves its ID/question and a deliberate retry reuses it', async () => {
  const h = harness({ sendMessage: async () => ({ ok: false, kind: 'technical', status: 503 }), getMessages: async () => page([message(1)]) }, null);
  await h.controller.submit();
  assert.equal(h.state.conversationId, u(8));
  assert.equal(h.effects.draft, question);
  assert.equal(h.state.lastOperation.conversationId, u(8));
  assert.equal(h.count('createConversation'), 1);
  assert.equal(h.count('sendMessage'), 1);
  await h.controller.submit(); // Explicit user action, never an automatic replay.
  assert.equal(h.count('createConversation'), 1);
  assert.equal(h.count('sendMessage'), 2);
});

test('detached failure after create recovers original question and persisted history without another creation', async () => {
  const creating = deferred();
  const h = harness({ createConversation: () => creating.promise, sendMessage: async () => ({ ok: false, kind: 'network' }), getMessages: async (id) => page([message(id === u(8) ? 1 : 70)]) }, null);
  const send = h.controller.submit();
  await h.controller.openConversation(u(7));
  creating.resolve({ ok: true, data: conversation(8) });
  await send;
  assert.equal(h.state.conversationId, u(7));
  assert.deepEqual(h.state.messages.map((m) => m.id), [u(70)]);
  assert.match(h.state.operationNotice, /precisa de atenção/);
  await h.controller.recoverOperation();
  assert.equal(h.state.conversationId, u(8));
  assert.equal(h.effects.draft, question);
  assert.deepEqual(h.state.messages.map((m) => m.id), [u(1)]);
  assert.equal(h.count('createConversation'), 1);
  assert.equal(h.count('sendMessage'), 1);
});

for (const outcome of [{ kind: 'timeout' }, { kind: 'network' }, ...[500, 502, 503].map((status) => ({ kind: 'technical', status })), { kind: 'unexpected', status: 201 }]) {
  test(`uncertain creation ${outcome.kind}/${outcome.status ?? 0} retains context and never guesses a Conversation`, async () => {
    const h = harness({ createConversation: async () => ({ ok: false, ...outcome }) }, null);
    await h.controller.submit();
    assert.equal(h.count('createConversation'), 1);
    assert.equal(h.count('sendMessage'), 0);
    assert.equal(h.state.conversationId, null); // Even though refresh returned a newer Conversation #8.
    assert.equal(h.state.selectedAssistant, 3);
    assert.equal(h.effects.draft, question);
    assert.equal(h.state.creationUncertain, true);
    assert.match(h.state.error, /Ela pode ter sido criada/);
    assert.equal(h.state.sending, false);
    assert.equal(h.count('listConversations'), 1);
    await h.controller.loadConversations(true); // Safe inspection action, not a create retry.
    assert.equal(h.count('createConversation'), 1);
    assert.equal(h.count('sendMessage'), 0);
  });
}

for (const outcome of [{ kind: 'validation', status: 400 }, { kind: 'inactive', status: 409 }, { kind: 'throttled', status: 429 }, { kind: 'forbidden', status: 403, unsafe: true }, { kind: 'authentication', status: 401 }]) {
  test(`known creation rejection ${outcome.status} does not imply persistence or retry`, async () => {
    const h = harness({ createConversation: async () => ({ ok: false, ...outcome }) }, null);
    await h.controller.submit();
    assert.equal(h.count('createConversation'), 1);
    assert.equal(h.count('sendMessage'), 0);
    assert.equal(h.count('getMessages'), 0);
    assert.equal(h.state.creationUncertain, false);
    assert.equal(h.effects.draft, question);
    if (outcome.status === 401) assert.deepEqual(h.effects.logins, ['/chat/']);
    else assert.doesNotMatch(h.state.error, /Ela pode ter sido criada/);
  });
}

test('uncertain detached creation can recover its Assistant and question without attaching a guessed ID', async () => {
  const creating = deferred();
  const h = harness({ createConversation: () => creating.promise }, null);
  const send = h.controller.submit();
  await h.controller.openConversation(u(7));
  creating.resolve({ ok: false, kind: 'timeout' });
  await send;
  assert.equal(h.state.conversationId, u(7));
  assert.match(h.state.operationNotice, /Ela pode ter sido criada/);
  await h.controller.recoverOperation();
  assert.equal(h.state.conversationId, null);
  assert.equal(h.state.selectedAssistant, 3);
  assert.equal(h.effects.draft, question);
  assert.equal(h.state.creationUncertain, true);
  assert.equal(h.count('createConversation'), 1);
  assert.equal(h.count('sendMessage'), 0);
});

test('shared controller guard blocks duplicate create/send and releases on completion', async () => {
  const creating = deferred();
  const h = harness({ createConversation: () => creating.promise }, null);
  const send = h.controller.submit();
  await h.controller.submit();
  assert.equal(h.count('createConversation'), 1);
  creating.resolve({ ok: true, data: conversation(8) });
  await send;
  assert.equal(h.count('sendMessage'), 1);
  assert.equal(h.state.sending, false);
  assert.equal(h.effects.draft, '');
});

test('stale history never replaces the newly selected Conversation', async () => {
  const history = deferred();
  const h = harness({ getMessages: () => history.promise });
  const loading = h.controller.loadHistory();
  await h.controller.draft(4);
  history.resolve(page([message(1)]));
  await loading;
  assert.equal(h.state.selectedAssistant, 4);
  assert.equal(h.state.conversationId, null);
  assert.deepEqual(h.state.messages, []);
});

test('ordinary resource 403, unsafe 403, institutional 403 and 401 stay distinct with no replay', async () => {
  const ordinary = harness({ getMessages: async () => ({ ok: false, kind: 'forbidden', status: 403 }) });
  await ordinary.controller.loadHistory();
  assert.equal(ordinary.state.error, 'Sem acesso.');
  const unsafe = harness({ sendMessage: async () => ({ ok: false, kind: 'forbidden', status: 403, unsafe: true }) });
  await unsafe.controller.submit();
  assert.match(unsafe.state.error, /Se sua sessão foi atualizada, recarregue/);
  assert.equal(unsafe.count('sendMessage'), 1);
  assert.equal(unsafe.count('getMessages'), 0);
  assert.deepEqual(unsafe.effects.logins, []);
  const institutional = harness({ getMe: async () => ({ ok: false, kind: 'forbidden', status: 403 }) });
  await institutional.controller.boot();
  assert.equal(institutional.state.accountError, 'Sua conta não possui uma instituição ativa.');
  assert.equal(institutional.count('listAssistants'), 0);
  const expired = harness({ getMe: async () => ({ ok: false, kind: 'authentication', status: 401 }) });
  await expired.controller.boot();
  assert.deepEqual(expired.effects.logins, [`/chat/?conversation=${u(7)}`]);
});
