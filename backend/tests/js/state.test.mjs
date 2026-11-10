import { u } from './public-id-fixtures.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { createState, selectView, beginSend, finishSend, failSend, attachConversation, reconcileTurn, mergeMessages, ticket, isCurrent, applyHistory, lastPage, hasMore, isUncertain, errorText, uncertaintyText } from '../../apps/web/static/web/js/state.js';
const message = (id, role = 'user', sources = []) => ({ id: u(id), role, content: `message ${id}`, sources });
const ready = () => { const state = createState(); state.assistants = [{ id: 3, is_active: true }, { id: 4, is_active: false }]; state.ready = true; return state; };

test('selecting Assistant and preparing a draft creates no Conversation', () => {
  const state = ready();
  selectView(state, 3);
  assert.equal(state.selectedAssistant, 3);
  assert.equal(state.conversationId, null);
  assert.deepEqual(state.messages, []);
});

test('shared guard covers create and send, and creation retains URL-associated identity', () => {
  const state = ready(); selectView(state, 3);
  const request = beginSend(state, '  question\n ');
  assert.equal(state.pending.content, '  question\n ');
  assert.equal(typeof state.pending.id, 'string');
  assert.equal(beginSend(state, 'duplicate'), null);
  assert.equal(attachConversation(state, request, u(12)), true);
  assert.equal(state.conversationId, u(12));
  assert.equal(request.conversationId, u(12));
  assert.equal(isCurrent(state, request), true);
  failSend(state, request, false); finishSend(state, request);
  assert.equal(state.conversationId, u(12));
  assert.equal(state.sending, false);
});

test('send validation rejects blank, oversized, inactive, unready and loading states', () => {
  const state = ready(); selectView(state, 3);
  for (const text of ['', ' \n ', 'x'.repeat(4001), null]) assert.equal(beginSend(state, text), null);
  selectView(state, 4); assert.equal(beginSend(state, 'q'), null);
  selectView(state, 3); state.loading = true; assert.equal(beginSend(state, 'q'), null);
  state.loading = false; state.loadingOlder = true; assert.equal(beginSend(state, 'q'), null);
  state.loadingOlder = false; state.ready = false; assert.equal(beginSend(state, 'q'), null);
});

test('success replaces optimistic message, deduplicates persisted IDs and preserves server order', () => {
  const state = ready(); selectView(state, 3, u(12));
  state.messages = [message(2, 'assistant')];
  const request = beginSend(state, 'q');
  reconcileTurn(state, request, { status: 'answered', user_message: message(1), assistant_message: message(2, 'assistant') });
  finishSend(state, request);
  assert.deepEqual(state.messages.map((m) => m.id), [u(1), u(2)]);
  assert.equal(state.pending, null);
  assert.equal(state.sending, false);
});

test('switching Conversation clears messages, sources and pending state; late success cannot contaminate it', () => {
  const state = ready(); selectView(state, 3, u(12));
  state.messages = [message(2, 'assistant', [{ document_id: 1, document_name: 'Old source' }])];
  const request = beginSend(state, 'old');
  selectView(state, 3, u(13));
  assert.deepEqual(state.messages, []);
  assert.equal(state.pending, null);
  assert.equal(reconcileTurn(state, request, { status: 'answered', user_message: message(3), assistant_message: message(4, 'assistant') }), false);
  assert.equal(applyHistory(state, request, [message(8)], 1), false);
  assert.equal(failSend(state, request, true), false);
  assert.equal(attachConversation(state, request, u(99)), false);
  finishSend(state, request);
  assert.equal(state.conversationId, u(13));
  assert.equal(state.sending, false);
  assert.deepEqual(state.messages, []);
});

test('switching away and back to the same ID still rejects old generations', () => {
  const state = ready(); selectView(state, 3, u(12));
  const old = ticket(state);
  selectView(state, 3, u(13)); selectView(state, 3, u(12));
  assert.equal(isCurrent(state, old), false);
});

test('uncertain failure removes optimistic state and history restores only persisted records', () => {
  const state = ready(); selectView(state, 3, u(12));
  const request = beginSend(state, 'q');
  failSend(state, request, true);
  assert.equal(state.pending, null);
  applyHistory(state, request, [message(7)], 1);
  finishSend(state, request);
  assert.deepEqual(state.messages.map((m) => m.id), [u(7)]);
  assert.equal(state.uncertain, true);
  assert.equal(state.sending, false);
  assert.match(uncertaintyText, /Verifique o histórico/);
});

test('insufficient context is normal and historical content never reconstructs status', () => {
  const state = ready(); selectView(state, 3, u(12));
  const request = beginSend(state, 'q');
  reconcileTurn(state, request, { status: 'insufficient_context', user_message: message(1), assistant_message: message(2, 'assistant') });
  finishSend(state, request);
  assert.equal(state.answerStatus, 'insufficient_context');
  assert.equal(state.error, '');
  const next = beginSend(state, 'next question');
  assert.equal(state.answerStatus, null);
  failSend(state, next, true); finishSend(state, next);
  selectView(state, 3, u(12));
  applyHistory(state, ticket(state), [{ ...message(2, 'assistant'), content: 'Não encontrei informação suficiente na documentação disponível.' }], 1);
  assert.equal(state.answerStatus, null);
});

test('history pages deduplicate and prepend in server chronological order', () => {
  const state = ready(); selectView(state, 3, u(12));
  const request = ticket(state);
  applyHistory(state, request, [message(101), message(102), message(103)], 2);
  assert.equal(state.olderPage, 1);
  applyHistory(state, request, [message(1), message(101)], 1, true);
  assert.deepEqual(state.messages.map((m) => m.id), [u(1), u(101), u(102), u(103)]);
  assert.equal(state.olderPage, 0);
  assert.deepEqual(mergeMessages([message(1)], [message(1)]) .map((m) => m.id), [u(1)]);
});

test('page bounds cover empty, first and final history pages', () => {
  assert.equal(lastPage(0), 1); assert.equal(lastPage(100), 1); assert.equal(lastPage(101), 2); assert.equal(lastPage(205), 3);
  assert.equal(hasMore(21, 1), true); assert.equal(hasMore(20, 1), false);
});

test('only uncertain outcomes request reconciliation and errors remain safe Portuguese text', () => {
  for (const kind of ['technical', 'network', 'timeout', 'unexpected']) assert.equal(isUncertain({ kind }), true);
  for (const kind of ['validation', 'inactive', 'throttled', 'forbidden']) assert.equal(isUncertain({ kind }), false);
  assert.equal(errorText({ kind: 'forbidden' }), 'Sem acesso.');
  assert.equal(errorText({ kind: 'unavailable' }), 'Conversa indisponível.');
  assert.match(errorText({ kind: 'throttled', retryAfter: 42 }), /42 segundos/);
});
