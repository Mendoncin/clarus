import { u } from './public-id-fixtures.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { createController as chatController } from '../../apps/web/static/web/js/controller.js';
import { createState, selectView } from '../../apps/web/static/web/js/state.js';
import { render as chatRender } from '../../apps/web/static/web/js/render.js';
import { createApi as chatApi } from '../../apps/web/static/web/js/api.js';
import { createController as widgetController } from '../../apps/widget/static/widget/js/controller.js';
import { makeRenderer } from '../../apps/widget/static/widget/js/render.js';
import { createApi as widgetApi } from '../../apps/widget/static/widget/js/api.js';

const feedback = { rating: 'positive', comment: 'Confirmado', created_at: '2026-11-01T00:00:00Z', updated_at: '2026-11-01T00:00:00Z' };
const message = (id = 2, role = 'assistant') => ({ id: u(id), role, content: 'Original', created_at: feedback.created_at, sources: [{ document_id: 9, document_name: 'Fonte preservada' }], feedback: null });
const ok = (data) => ({ ok: true, data });
const page = (results) => ok({ count: results.length, results });
const deferred = () => { let resolve; const promise = new Promise((r) => { resolve = r; }); return { resolve, promise }; };
const credential = { token: 'a'.repeat(43), expires_at: '2099-01-01T00:00:00Z' };
function chat(overrides = {}, effects = {}) {
  const state = createState(); state.ready = true;
  state.assistants = [{ id: 3, name: 'A', is_active: true }]; selectView(state, 3, u(7));
  state.messages = [message(1, 'user'), message()];
  effects.draft = 'Pergunta preservada'; effects.logins = []; effects.urls = [];
  const api = { rateMessage: async () => ok(feedback), getMessages: async () => page([{ ...message(), feedback }]), listConversations: async () => page([]), ...overrides };
  const controller = chatController({ state, api, ui: { render() {}, setDraft: (v) => { effects.draft = v; }, getDraft: () => effects.draft, focusDraft() {}, login: (v) => effects.logins.push(v), syncUrl: (v) => effects.urls.push(v) } });
  return { controller, state, effects, api };
}
async function widget(overrides = {}) {
  let stored = credential;
  const api = { getMessages: async () => page([message(1, 'user'), message()]), rateMessage: async () => ok(feedback), ...overrides };
  const controller = widgetController({ api, storage: { read: () => stored, write: (v) => { stored = v; }, clear: () => { stored = null; } } });
  await controller.init(); controller.setDraft('Pergunta preservada');
  return { controller, state: controller.state, api, stored: () => stored };
}

test('Chat saves confirmed feedback only, blocks duplicate submissions, preserves all message fields and drafts', async () => {
  const pending = deferred(); let calls = 0;
  const h = chat({ rateMessage: (...args) => { calls++; assert.deepEqual(args, [u(7), u(2), 'negative', 'Texto']); return pending.promise; } });
  h.controller.feedbackEditor(u(2)); h.controller.feedbackEditor(u(2), 'Texto');
  const before = structuredClone(h.state.messages);
  const first = h.controller.rateMessage(u(7), u(2), 'negative');
  assert.equal(h.state.feedbackUi[u(2)].saving, true); assert.equal(h.state.messages[1].feedback, null);
  await h.controller.rateMessage(u(7), u(2), 'positive'); assert.equal(calls, 1);
  pending.resolve(ok({ ...feedback, rating: 'negative', comment: 'Texto' })); await first;
  assert.equal(h.state.feedbackUi[u(2)].saving, false); assert.equal(h.state.messages[1].feedback.rating, 'negative');
  assert.deepEqual(h.state.messages.map(({ feedback, ...m }) => m), before.map(({ feedback, ...m }) => m));
  assert.equal(h.effects.draft, 'Pergunta preservada'); assert.equal(h.state.sending, false);
  assert.equal(h.state.conversationId, u(7));
});

for (const [kind, status] of [['validation', 400], ['forbidden', 403], ['unavailable', 404], ['inactive', 409], ['throttled', 429], ['technical', 500], ['network', 0], ['timeout', 0]]) {
  test(`Chat Feedback ${status}/${kind} stays local without resetting navigation or generation state`, async () => {
    const h = chat({ rateMessage: async () => ({ ok: false, kind, status, retryAfter: status === 429 ? 12 : null }) });
    const before = structuredClone(h.state.messages);
    await h.controller.rateMessage(u(7), u(2), 'positive');
    assert.equal(h.state.conversationId, u(7)); assert.deepEqual(h.state.messages, before);
    assert.equal(h.state.assistants[0].is_active, true); assert.equal(h.effects.draft, 'Pergunta preservada');
    assert.equal(h.state.error, ''); assert.ok(h.state.feedbackUi[u(2)].error); assert.deepEqual(h.effects.urls, []);
    if (status === 429) assert.match(h.state.feedbackUi[u(2)].error, /12 segundos/);
  });
}

test('Chat Feedback 401 follows login and never invokes send recovery', async () => {
  const h = chat({ rateMessage: async () => ({ ok: false, kind: 'authentication', status: 401 }), getMessages: () => assert.fail('unexpected recovery') });
  await h.controller.rateMessage(u(7), u(2), 'positive'); assert.deepEqual(h.effects.logins, [`/chat/?conversation=${u(7)}`]);
});

for (const response of [ok(feedback), { ok: false, kind: 'unavailable', status: 404 }]) {
  test(`late Chat Feedback ${response.ok ? 'success' : 'failure'} cannot modify another view even with reused Message ID`, async () => {
    const pending = deferred(); const h = chat({ rateMessage: () => pending.promise });
    const first = h.controller.rateMessage(u(7), u(2), 'positive');
    selectView(h.state, 3, u(8)); h.state.messages = [message()];
    pending.resolve(response); await first;
    assert.equal(h.state.conversationId, u(8)); assert.equal(h.state.messages[0].feedback, null);
    assert.deepEqual(h.state.feedbackUi, {}); assert.equal(h.state.error, '');
  });
}

test('reload restores authoritative Feedback and rating changes preserve existing comments', async () => {
  const h = chat(); await h.controller.loadHistory(); assert.deepEqual(h.state.messages[0].feedback, feedback);
  h.api.rateMessage = async (...args) => { assert.equal(args[3], feedback.comment); return ok({ ...feedback, rating: 'negative' }); };
  await h.controller.rateMessage(u(7), u(2), 'negative'); assert.equal(h.state.messages[0].feedback.rating, 'negative');
});

for (const channel of ['chat', 'widget']) {
  test(`${channel} controller rejects USER and invalid or temporary Feedback targets`, async () => {
    const h = channel === 'chat' ? chat({ rateMessage: () => assert.fail('invalid target') }) : await widget({ rateMessage: () => assert.fail('invalid target') });
    h.state.messages.push(message('pending-3'), message(-1));
    for (const id of [1, 'pending-3', -1, 999]) {
      h.controller.feedbackEditor(id);
      if (channel === 'chat') await h.controller.rateMessage(u(7), id, 'positive');
      else await h.controller.rateMessage(id, 'positive');
    }
    assert.deepEqual(h.state.feedbackUi, {});
  });
}

for (const [kind, status] of [['unavailable', 404], ['throttled', 429], ['validation', 400], ['technical', 500], ['network', 0], ['timeout', 0]]) {
  test(`Widget Feedback ${status}/${kind} preserves session, sources, composer and availability`, async () => {
    const h = await widget({ rateMessage: async () => ({ ok: false, kind, status, retryAfter: 17 }) });
    const before = structuredClone(h.state.messages);
    await h.controller.rateMessage(u(2), 'negative');
    assert.equal(h.state.unavailable, false); assert.equal(h.state.ended, false); assert.deepEqual(h.stored(), credential);
    assert.deepEqual(h.state.messages, before); assert.equal(h.state.draft, 'Pergunta preservada');
    assert.equal(h.state.error, ''); assert.match(h.state.feedbackUi[u(2)].error, /17 segundos/);
    assert.equal(h.state.sending, false);
  });
}

test('Widget duplicate guard, confirmed update and independent composer work during Feedback save', async () => {
  const pending = deferred(); let calls = 0;
  const h = await widget({ rateMessage: (...args) => { calls++; assert.deepEqual(args, [credential.token, u(2), 'positive', 'Draft']); return pending.promise; } });
  h.controller.feedbackEditor(u(2)); h.controller.feedbackEditor(u(2), 'Draft');
  const first = h.controller.rateMessage(u(2), 'positive');
  assert.equal(h.state.messages[1].feedback, null); assert.equal(h.state.feedbackUi[u(2)].saving, true);
  assert.equal(h.state.sending, false); await h.controller.rateMessage(u(2), 'negative'); assert.equal(calls, 1);
  pending.resolve(ok(feedback)); await first; assert.deepEqual(h.state.messages[1].feedback, feedback);
  assert.equal(h.state.feedbackUi[u(2)].saving, false); await h.controller.refresh(); assert.equal(h.state.messages[1].feedback, null);
  h.api.getMessages = async () => page([{ ...message(), feedback }]); await h.controller.refresh();
  assert.equal(h.state.messages[1].feedback.rating, 'positive');
});

test('Widget Feedback authentication clears session and keeps history without recreation or retry', async () => {
  let calls = 0;
  const h = await widget({ createSession: () => assert.fail('unexpected recreation'), rateMessage: async () => { calls++; return { ok: false, kind: 'authentication', status: 401 }; } });
  await h.controller.rateMessage(u(2), 'positive'); await h.controller.rateMessage(u(2), 'positive');
  assert.equal(calls, 1); assert.equal(h.stored(), null); assert.equal(h.state.credential, null); assert.equal(h.state.ended, true);
  assert.equal(h.state.messages.length, 2); assert.equal(h.state.draft, 'Pergunta preservada'); assert.equal(h.state.unavailable, false);
});

test('expired Widget credential blocks Feedback without HTTP or implicit recreation', async () => {
  const h = await widget({ rateMessage: () => assert.fail('expired session must not write') });
  h.state.credential = { ...credential, expires_at: '2000-01-01' };
  await h.controller.rateMessage(u(2), 'positive'); assert.equal(h.state.ended, true); assert.equal(h.stored(), null);
});

test('late Widget Feedback cannot affect a deliberately started new session', async () => {
  const pending = deferred(); const h = await widget({ rateMessage: () => pending.promise });
  const first = h.controller.rateMessage(u(2), 'positive'); h.controller.newConversation(); h.state.messages = [message()];
  pending.resolve(ok(feedback)); await first; assert.equal(h.state.messages[0].feedback, null); assert.deepEqual(h.state.feedbackUi, {});
});

test('both API clients use PUT and their exact credential/CSRF contracts', async () => {
  const calls = []; const fetchImpl = async (...args) => { calls.push(args); return { ok: true, status: 201, json: async () => feedback }; };
  const api = chatApi({ fetchImpl, csrfToken: 'csrf' }); assert.equal((await api.rateMessage(u(7), u(2), 'positive', '')).ok, true);
  const widget = widgetApi({ fetchImpl, publicId: '12345678-1234-1234-1234-123456789abc' });
  assert.equal((await widget.rateMessage(credential.token, u(2), 'negative', 'Text')).ok, true);
  assert.equal(calls[0][0], `/api/conversations/${u(7)}/messages/${u(2)}/feedback/`);
  assert.equal(calls[1][0], `/api/widget/12345678-1234-1234-1234-123456789abc/messages/${u(2)}/feedback/`);
  for (const [, request] of calls) assert.equal(request.method, 'PUT');
  assert.equal(calls[0][1].credentials, 'same-origin'); assert.equal(calls[0][1].headers['X-CSRFToken'], 'csrf');
  assert.equal(calls[1][1].credentials, 'omit'); assert.equal(calls[1][1].headers.Authorization, `Widget ${credential.token}`);
  assert.equal(calls[1][1].headers['X-CSRFToken'], undefined);
});

function dom() {
  const ids = new Map(); let document;
  function element(tag = 'div') {
    return { tag, children: [], dataset: {}, attributes: {}, textContent: '', value: '', className: '', style: { setProperty() {} }, scrollHeight: 100, scrollTop: 0, clientHeight: 100,
      setAttribute(k, v) { this.attributes[k] = v; }, replaceChildren(...children) { if (this.children.flatMap(all).includes(document.activeElement)) document.activeElement = document.body; this.children = children; }, append(...children) { this.children.push(...children); },
      focus() { if (!this.disabled) document.activeElement = this; }, setSelectionRange(start, end, direction) { this.selectionStart = start; this.selectionEnd = end; this.selectionDirection = direction; } };
  }
  const all = (root) => [root, ...root.children.flatMap(all)];
  document = { activeElement: null, documentElement: element(), createElement: element, getElementById(id) { if (id.startsWith("feedback-") && id !== "feedback-status") return [...ids.values()].flatMap(all).find(e => e.id === id) ?? null; if (!ids.has(id)) ids.set(id, element()); return ids.get(id); }, querySelector(selector) { return [...ids.values()].flatMap(all).find((e) => selector === `textarea[data-feedback-draft="${e.dataset.feedbackDraft}"]` && e.tag === 'textarea'); } };
  document.body = element("body"); document.activeElement = document.body;
  return { document, ids, all };
}

for (const channel of ['chat', 'widget']) {
  test(`${channel} full renderer shows only persisted ASSISTANT controls, selected buttons, safe drafts and preserved caret across unrelated renders`, async () => {
    const h = dom(); const previous = globalThis.document; globalThis.document = h.document;
    try {
      const fixture = channel === 'chat' ? chat() : await widget();
      const state = fixture.state;
      state.messages = [message(1, 'user'), { ...message(), feedback }, message('temporary'), message(-3)];
      state.pending = message('pending', 'assistant');
      const render = channel === 'chat' ? chatRender : makeRenderer(h.document, { name: 'A', primary_color: '#245b48' });
      const malicious = '<img src=x onerror=alert(1)>\n\tTexto';
      fixture.controller.feedbackEditor(u(2)); fixture.controller.feedbackEditor(u(2), malicious);
      render(state);
      let controls = h.all(h.ids.get('messages')).filter((e) => e.className === 'feedback');
      assert.equal(controls.length, 1);
      assert.equal(controls[0].children[0].attributes['aria-pressed'], 'true');
      assert.equal(controls[0].children[1].attributes['aria-pressed'], 'false');
      let input = h.document.querySelector(`textarea[data-feedback-draft="${u(2)}"]`);
      assert.equal(input.value, malicious); assert.equal(input.maxLength, 1000);
      input.focus(); input.setSelectionRange(4, 9, 'backward');
      state.feedbackUi[u(2)].error = 'Local error'; state.loading = true; render(state);
      input = h.document.querySelector(`textarea[data-feedback-draft="${u(2)}"]`);
      assert.equal(input.value, malicious); assert.equal(h.document.activeElement, input);
      assert.deepEqual([input.selectionStart, input.selectionEnd, input.selectionDirection], [4, 9, 'backward']);
      state.feedbackUi[u(2)].saving = true; render(state);
      controls = h.all(h.ids.get('messages')).filter((e) => e.className === 'feedback');
      assert.ok(controls[0].children.filter((e) => e.tag === 'button').every((e) => e.attributes['aria-disabled'] === 'true'));
      assert.ok(!h.all(h.ids.get('messages')).some((e) => 'innerHTML' in e || e.attributes.onclick || e.attributes.style));
    } finally { globalThis.document = previous; }
  });
}


for (const channel of ['chat', 'widget']) {
  test(`${channel} busy buttons retain focus, editor closure falls back locally, and unrelated focus is respected`, async () => {
    const h = dom(); const previous = globalThis.document; globalThis.document = h.document;
    try {
      const fixture = channel === 'chat' ? chat() : await widget();
      const state = fixture.state; state.messages[1].feedback = feedback;
      state.feedbackUi[u(2)] = { open: true, draft: 'Draft', saving: false };
      const render = channel === 'chat' ? chatRender : makeRenderer(h.document, { name: 'A', primary_color: '#245b48' });
      render(state);
      for (const action of ['positive', 'negative', 'comment', 'save']) {
        h.document.getElementById(`feedback-${u(2)}-${action}`).focus();
        state.feedbackUi[u(2)].saving = true; render(state);
        assert.equal(h.document.activeElement.id, `feedback-${u(2)}-${action}`);
        assert.equal(h.document.activeElement.attributes['aria-disabled'], 'true');
        state.feedbackUi[u(2)].saving = false; render(state);
        assert.equal(h.document.activeElement.id, `feedback-${u(2)}-${action}`);
      }
      h.document.getElementById(`feedback-${u(2)}-draft`).focus();
      state.feedbackUi[u(2)].open = false; render(state);
      assert.equal(h.document.activeElement.id, `feedback-${u(2)}-comment`);
      const question = h.document.getElementById('question'); question.focus();
      state.feedbackUi[u(2)].error = 'Local error'; render(state);
      assert.equal(h.document.activeElement, question);
      h.document.getElementById(`feedback-${u(2)}-positive`).focus();
      state.feedbackUi = {}; render(state);
      assert.equal(h.document.activeElement, h.document.body, 'new view must not inherit old feedback focus');
    } finally { globalThis.document = previous; }
  });
  test(`${channel} Feedback announcements keep one persistent node through success, failure and navigation`, async () => {
    const h = dom(); const previous = globalThis.document; globalThis.document = h.document;
    try {
      const fixture = channel === 'chat' ? chat() : await widget();
      const render = channel === 'chat' ? chatRender : makeRenderer(h.document, { name: 'A', primary_color: '#245b48' });
      const region = h.document.getElementById('feedback-status');
      for (const text of ['Salvando avaliação…', 'Avaliação salva.', 'Não foi possível salvar a avaliação.', '']) {
        fixture.state.feedbackAnnouncement = text; render(fixture.state);
        assert.equal(h.document.getElementById('feedback-status'), region); assert.equal(region.textContent, text);
      }
      assert.ok(h.all(h.ids.get('messages')).every(e => e.attributes.role !== 'status'));
    } finally { globalThis.document = previous; }
  });
}
