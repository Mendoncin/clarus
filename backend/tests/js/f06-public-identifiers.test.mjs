import test from 'node:test';
import assert from 'node:assert/strict';
import { u } from './public-id-fixtures.mjs';
import { createApi, publicId } from '../../apps/web/static/web/js/api.js';
import { createApi as widgetApi } from '../../apps/widget/static/widget/js/api.js';
import { mergeMessages } from '../../apps/web/static/web/js/state.js';
import { mergeMessages as widgetMerge } from '../../apps/widget/static/widget/js/state.js';
import { createController } from '../../apps/web/static/web/js/controller.js';
import { createState } from '../../apps/web/static/web/js/state.js';
import { readFile } from 'node:fs/promises';

test('F06 A04/A07 canonical UUIDv4 only; integers cannot reach secure HTTP lookups', () => {
  const api = createApi({ fetchImpl: () => assert.fail('invalid ID reached HTTP') });
  const widget = widgetApi({ publicId: u(3), fetchImpl: () => assert.fail('invalid ID reached HTTP') });
  for (const id of [1, '1', '123', '', null, {}, u(1).replace('-4000-', '-1000-'), u(1).replaceAll('-', ''), `{${u(1)}}`, `urn:uuid:${u(1)}`, '../1']) {
    assert.equal(publicId(id), null);
    assert.throws(() => api.getMessages(id), TypeError);
    assert.throws(() => api.rateMessage(u(1), id, 'positive'), TypeError);
    assert.throws(() => widget.rateMessage('a'.repeat(43), id, 'positive'), TypeError);
  }
});

for (const [channel, merge] of [['Chat', mergeMessages], ['Widget', widgetMerge]]) {
  test(`F06 A08 ${channel}: chronological server pages survive nonordered UUIDs and tied timestamps`, () => {
    const rows = [9, 1, 8, 2].map(n => ({ id: u(n), created_at: '2026-11-01T00:00:00Z', role: 'assistant', content: String(n) }));
    assert.deepEqual(merge(rows.slice(0, 3), rows.slice(2)), rows);
    assert.deepEqual(merge(rows.slice(0, 2), rows.slice(1)), rows);
    assert.deepEqual(merge([{ id: 77 }, { id: 'pending' }], rows), rows);
  });
}

test('F06 A04: restoring an integer browser URL shows unavailable without any resolver', async () => {
  const state = createState(); state.ready = true;
  const controller = createController({ state, api: new Proxy({}, { get: () => () => assert.fail('legacy URL triggered API') }), ui: { getConversationParam: () => '123', render() {}, syncUrl() {} } });
  await controller.restoreLocation();
  assert.match(state.error, /Conversa indisponível/);
  assert.equal(state.conversationId, null);
});

test('F06 coordinated cache version covers entries and every transitive module import', async () => {
  for (const app of ['web', 'widget']) {
    const folder = new URL(`../../apps/${app}/static/${app}/js/`, import.meta.url);
    for (const file of ['main.js', 'api.js', 'controller.js', 'render.js', 'state.js']) {
      const source = await readFile(new URL(file, folder), 'utf8');
      const imports = [...source.matchAll(/from "(\.\/[^\"]+)"/g)].map(m => m[1]);
      assert.ok(imports.every(path => path.endsWith('?v=f06')), file);
    }
  }
});
