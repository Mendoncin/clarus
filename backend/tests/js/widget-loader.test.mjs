import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import { readFileSync } from 'node:fs';
const code = readFileSync(new URL('../../apps/widget/static/widget/loader.js', import.meta.url), 'utf8');
const id = '12345678-1234-1234-1234-123456789abc';
function host({ assistant = id, src = 'https://clarus.example/static/widget/loader.js', ready = 'complete' } = {}) {
  const events = {}; const children = [];
  const document = { currentScript: { src, getAttribute: () => assistant }, readyState: ready,
    addEventListener: (name, fn) => { events[name] = fn; },
    createElement: (tag) => ({ tag, attributes: {}, contentWindow: {}, style: { setProperty(k, v) { this[k] = v; } }, setAttribute(k, v) { this.attributes[k] = v; } }),
    body: { appendChild: (child) => children.push(child) },
  };
  const window = { innerWidth: 375, innerHeight: 700, addEventListener: (name, fn) => { events[name] = fn; } };
  const context = vm.createContext({ document, window, URL, Set });
  const run = () => vm.runInContext(code, context);
  run(); return { document, window, events, children, run };
}
test('loader derives origin, builds only the approved frame URL and mounts once', () => {
  const h = host(); h.run(); assert.equal(h.children.length, 1);
  const frame = h.children[0]; assert.equal(frame.src, `https://clarus.example/widget/${id}/`);
  assert.equal(frame.style.position, 'fixed'); assert.equal(frame.style.width, '72px');
  assert.equal(frame.attributes.sandbox, 'allow-scripts allow-same-origin allow-forms');
});
test('async/defer DOM loading is deferred and duplicate initialization is suppressed before readiness', () => {
  const h = host({ready:'loading'}); h.run(); assert.equal(h.children.length, 0);
  h.events.DOMContentLoaded(); assert.equal(h.children.length, 1);
});
for (const assistant of [null, '', '1', '../escape', 'https://evil.example', id + '/']) test(`invalid assistant ${assistant} fails safely`, () => {
  assert.equal(host({assistant}).children.length, 0);
});
test('unsupported script source or absent currentScript fail safely', () => {
  assert.equal(host({src:'javascript:alert(1)'}).children.length, 0);
  const h = host({assistant:null}); h.document.currentScript = null; h.run(); assert.equal(h.children.length, 0);
});
test('postMessage validates origin, source and complete bounded schema', () => {
  const h = host(); const f = h.children[0];
  const valid = { origin:'https://clarus.example', source:f.contentWindow, data:{source:'clarus-widget',type:'resize',state:'open'} };
  for (const invalid of [
    {...valid,origin:'https://evil.example'}, {...valid,source:{}}, {...valid,data:null},
    {...valid,data:[]}, {...valid,data:{...valid.data,state:'huge'}},
    {...valid,data:{...valid.data,type:'token'}}, {...valid,data:{...valid.data,source:'other'}},
    {...valid,data:{...valid.data,width:100000}}, {...valid,data:{...valid.data,token:'private'}},
  ]) { h.events.message(invalid); assert.equal(f.style.width, '72px'); }
  h.events.message(valid); assert.equal(f.style.width, '351px'); assert.equal(f.style.height, '600px');
  h.window.innerWidth = 320; h.events.resize(); assert.equal(f.style.width,'296px');
  h.events.message({...valid,data:{...valid.data,state:'closed'}}); assert.equal(f.style.height, '72px');
});
