import test from 'node:test';
import assert from 'node:assert/strict';
import {createPanelController} from '../../apps/web/static/web/js/panel/controller.js';
const ok = data => ({ok: true, data});
const page = (results = []) => ok({results, count: results.length, next: null});
const deferred = () => {let resolve; const promise = new Promise(r => {resolve=r;}); return {resolve, promise};};
function setup(overrides = {}) {
  const events = [], calls = [];
  const ui = new Proxy({}, {get: (_, method) => (...args) => events.push([method, ...args])});
  const api = new Proxy({me: async () => ok({id:1,role:'admin',institution:{name:'A'}}), assistants: async () => page([{id:7, name:'A', widget_enabled:false}]), ...overrides}, {get: (target, method) => async (...args) => {calls.push([method,...args]); return target[method] ? target[method](...args) : ['users','documents','feedback'].includes(method) ? page() : ok({});}});
  const confirmations = [];
  const panel = createPanelController({api, ui, confirm: async text => {confirmations.push(text); return true;}});
  return {panel, calls, events, confirmations};
}

test('startup authenticates, loads Assistant pages, selects section and handles empty results', async () => {
  const {panel, calls, events} = setup(); await panel.start('documentos');
  assert.deepEqual(calls.map(c=>c[0]), ['me','assistants','documents']);
  assert.equal(panel.state.section, 'documentos');
  assert.ok(events.some(e=>e[0]==='loading' && e[2]===true));
  assert.ok(events.some(e=>e[0]==='list' && e[1]==='documentos' && e[2].results.length===0));
  await panel.select('invalid'); assert.equal(panel.state.section,'visao-geral');
});

test('member startup never requests administrative data', async () => {
  const {panel,calls} = setup({me: async()=>ok({role:'member'})}); await panel.start();
  assert.deepEqual(calls.map(c=>c[0]),['me']);
});

test('filters and pages survive refresh and latest response wins across leave-and-return', async () => {
  const old = deferred(); let count=0;
  const {panel,events,calls} = setup({documents: async () => ++count===1 ? old.promise : page([{id:count}])});
  const initial = panel.select('documentos');
  await panel.select('usuarios'); await panel.select('documentos');
  old.resolve(page([{id:999}])); await initial;
  assert.deepEqual(panel.state.pages.documentos.results,[{id:2}]);
  await panel.filter('documentos',{status:'failed',assistant:7}); await panel.refresh();
  assert.equal(calls.at(-1)[1].status,'failed');
  assert.equal(events.filter(e=>e[0]==='list' && e[2].results[0]?.id===999).length,0);
});

test('create metadata then upload, preserve Document on upload failure without duplicates', async () => {
  const {panel,calls,events} = setup({createDocument:async()=>ok({id:3}), upload:async()=>({ok:false,status:400})});
  await panel.select('documentos');
  await panel.createDocument({name:'N',assistant:7},'file');
  assert.equal(panel.state.createdDocument.id,3);
  assert.deepEqual(calls.filter(c=>['createDocument','upload'].includes(c[0])).map(c=>c[0]),['createDocument','upload']);
  assert.ok(events.some(e=>e[0]==='error' && e[2].includes('Documento criado (#3)')));
  await panel.createDocument({name:'N',assistant:7},'file');
  assert.equal(calls.filter(c=>c[0]==='createDocument').length,1);
  panel.newDocument(); assert.equal(panel.state.createdDocument,null);
});

test('uncertain creation, processing and user creation are never automatically repeated', async () => {
  const fail = async()=>({ok:false,status:503,uncertain:true});
  const {panel,calls}=setup({createDocument:fail,process:fail,createUser:fail});
  await panel.createDocument({name:'N'},'file'); await panel.process({id:3,status:'failed'}); await panel.createUser({email:'a@example.com'});
  assert.deepEqual(calls.map(c=>c[0]),['createDocument','process','createUser']);
});

test('busy action guards duplicate activations and READY processing warns about retrieval and indexing', async () => {
  const pending=deferred(); const {panel,calls,confirmations}=setup({process:()=>pending.promise});
  const first=panel.process({id:3,status:'ready'});
  await panel.process({id:3,status:'ready'});
  assert.equal(calls.filter(c=>c[0]==='process').length,1);
  assert.match(confirmations[0],/temporariamente/); assert.match(confirmations[0],/não garante/);
  pending.resolve(ok({})); await first;
});

test('upload retry, download, deletion confirmation and explicit refresh use existing operations', async()=>{
  const {panel,calls,confirmations}=setup();
  await panel.upload({id:3},'file'); await panel.download({id:3,file:{original_name:'safe.txt'}}); await panel.deleteDocument({id:3,name:'N'});
  assert.deepEqual(calls.slice(0,3).map(c=>c[0]),['upload','download','deleteDocument']);
  assert.match(confirmations[0],/trechos indexados/);
});

test('Assistant publication needs confirmation and prompt whitespace remains unchanged',async()=>{
  const {panel,calls,confirmations}=setup({saveAssistant:async()=>ok({id:7,system_prompt:'  exact\n '})});
  await panel.start('assistentes'); panel.selectAssistant(7);
  await panel.saveAssistant({system_prompt:'  exact\n ',widget_enabled:true});
  assert.match(confirmations[0],/visitantes anônimos/);
  assert.equal(calls.find(c=>c[0]==='saveAssistant')[2].system_prompt,'  exact\n ');
});

test('late Assistant save cannot overwrite a newer selection or draft', async()=>{
  const pending=deferred();const {panel,events}=setup({saveAssistant:()=>pending.promise});
  panel.state.assistants=[{id:1},{id:2}]; panel.selectAssistant(1);
  const save=panel.saveAssistant({name:'Updated'}); panel.selectAssistant(2);
  pending.resolve(ok({id:1,name:'Updated'})); await save;
  assert.equal(panel.state.selectedAssistant.id,2); assert.equal(events.filter(e=>e[0]==='assistantSaved').length,0);
});

test('user creation distinguishes email handoff failure and resend never returns a token', async()=>{
  const {panel,events,calls}=setup({createUser:async()=>ok({user:{id:9},invitation:{status:'delivery_unconfirmed',detail:'Conta preservada. Entrega não confirmada.'}}), invite:async()=>ok({status:'handed_off',detail:'Entregue ao backend.'})});
  await panel.select('usuarios'); await panel.createUser({email:'a@example.com'}); await panel.invite({id:9,email:'a@example.com'});
  assert.ok(events.some(e=>e[0]==='error' && e[2].includes('Conta preservada')));
  assert.equal(calls.filter(c=>c[0]==='invite').length,1);
});

test('role change confirmation, feedback filters and conflict errors are localized',async()=>{
  const {panel,calls,events,confirmations}=setup({saveUser:async()=>({ok:false,status:409,code:'last_institution_admin'})});
  await panel.saveUser({id:9,role:'admin',is_active:true},{role:'member',is_active:true});
  assert.match(confirmations[0],/papel/); assert.ok(events.some(e=>e[0]==='error' && /senha definida/.test(e[2])));
  await panel.select('feedbacks'); await panel.filter('feedbacks',{rating:'negative',assistant:7});
  assert.deepEqual(calls.at(-1),['feedback',{page:1,rating:'negative',assistant:7}]);
});
