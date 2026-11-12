import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {createPanelApi, errorMessage} from '../../apps/web/static/web/js/panel/api.js';
import {createPanelController} from '../../apps/web/static/web/js/panel/controller.js';
import {createPanelUI} from '../../apps/web/static/web/js/panel/render.js';
const state = name => ({state:name});
const report = (total=3) => ({definitions_version:5,cohort_month:'2026-10',quarter:'2026-Q4',utilization:{conversations_started:state('withheld_by_policy'),question_intensity:state('withheld_by_policy')},conversation_fallback:state('withheld_by_policy'),knowledge_gaps:{state:'withheld_by_policy',coverage:'partial',taxonomy_version:2,themes:[]},feedback_month:'2026-10',feedback_semantics:'current_state_by_created_at',feedback:{total,positive:total?total-1:0,negative:total?1:0,positive_rate:total?Math.round((total-1)/total*10000)/10000:null,negative_rate:total?Math.round(1/total*10000)/10000:null}});
const ok = data => ({ok:true,data});
const reply = (data={},status=200) => ({ok:status<400,status,json:async()=>data});
const deferred = () => {let resolve,reject;const promise=new Promise((done,fail)=>{resolve=done;reject=fail;});return {promise,resolve,reject};};
function setup(analytics=async()=>ok(report())) {
  const events=[],calls=[];
  const ui=new Proxy({}, {get:(_,method)=>(...args)=>events.push([method,...args])});
  const api={me:async()=>ok({role:'admin',institution:{name:'A'}}),assistants:async()=>ok({results:[],next:null}),summary:async()=>ok({}),analytics:filters=>{calls.push(filters);return analytics(filters);}};
  return {panel:createPanelController({api,ui}),calls,events};
}
function dom() {
  const nodes=new Map();
  const make=tag=>({tagName:tag.toUpperCase(),children:[],textContent:'',attributes:{},dataset:{},
    set innerHTML(_){throw Error('Unsafe HTML');},
    setAttribute(k,v){this.attributes[k]=v;},append(...items){this.children.push(...items);},replaceChildren(...items){this.children=items;},
  });
  return {activeElement:null,createElement:make,getElementById(id){if(!nodes.has(id))nodes.set(id,make('div'));return nodes.get(id);},querySelectorAll:()=>[]};
}
const text=node=>[node.textContent,...node.children.map(text)].join(' ');

test('API sends only month, relative URL and session credentials',async()=>{
  const calls=[],api=createPanelApi({fetchImpl:async(...args)=>{calls.push(args);return reply(report());}});
  await api.analytics();await api.analytics({month:'2026-10',period:'7d',assistant:12,page:9,institution_id:2});
  assert.deepEqual(calls.map(c=>c[0]),['/api/institution/analytics/cohorts/?','/api/institution/analytics/cohorts/?month=2026-10']);
  for(const [,opts] of calls){assert.equal(opts.method,'GET');assert.equal(opts.credentials,'same-origin');assert.equal(opts.headers.Authorization,undefined);assert.equal(opts.body,undefined);}
});

test('month filtering and navigation preserve one result scope',async()=>{
  const {panel,calls,events}=setup();await panel.start('analytics');
  assert.deepEqual(calls[0],{month:''});await panel.filter('analytics',{month:'2026-09'});await panel.refresh();
  assert.equal(calls.at(-1).month,'2026-09');assert.equal('page' in calls.at(-1),false);
  assert.ok(events.some(e=>e[0]==='section'&&e[1]==='analytics'));
  assert.equal(panel.state.analytics.feedback.total,3);
});

for(const result of [{ok:false,status:403},ok(report(99))])test('newer month wins over stale results/errors',async()=>{
  const old=deferred();let count=0;const {panel,events}=setup(async()=>++count===1?old.promise:ok(report(0)));
  const first=panel.select('analytics');await panel.filter('analytics',{month:'2026-09'});
  old.resolve(result);await first;assert.equal(panel.state.analytics.feedback.total,0);
  assert.equal(events.filter(e=>e[0]==='error'&&e[2].includes('Acesso negado')).length,0);
});

test('month drafts clear displayed values and invalidate pending responses',async()=>{
  const pending=deferred(),{panel}=setup(()=>pending.promise);
  const first=panel.select('analytics');panel.analyticsDraft({month:'2026-09'});
  pending.resolve(ok(report()));await first;
  assert.equal(panel.state.analytics,null);assert.deepEqual(panel.state.filters.analytics,{month:'2026-09'});
});

test('identical in-flight month queries share a request without polling',async()=>{
  const pending=deferred(),{panel,calls,events}=setup(()=>pending.promise);
  const first=panel.select('analytics'),second=panel.refresh();assert.equal(calls.length,1);
  pending.resolve(ok(report()));await Promise.all([first,second]);
  assert.equal(events.filter(e=>e[0]==='analytics'&&e[1]!==null).length,1);
});

test('leave and return invalidate the previous visit',async()=>{
  const pending=deferred(),{panel}=setup(()=>pending.promise);
  const first=panel.select('analytics');await panel.select('visao-geral');const returned=panel.select('analytics');
  pending.resolve(ok(report()));await Promise.all([first,returned]);assert.equal(panel.state.section,'analytics');
});

for(const status of [400,401,403,404,429,500,503])test(`safe ${status} errors clear old values`,async()=>{
  const api=createPanelApi({fetchImpl:async()=>reply({month:['<script>private traceback</script>'],detail:'SECRET'},status)});
  const result=await api.analytics({month:'bad'});assert.equal(result.status,status);assert.doesNotMatch(errorMessage(result),/script|SECRET|traceback/);
  const {panel,events}=setup(async()=>result);await panel.select('analytics');
  assert.equal(panel.state.analytics,null);assert.ok(events.some(e=>e[0]==='error'&&e[1]==='analytics'&&e[2]));
});

test('network and timeout failures remain safe and have no retries',async()=>{
  const failed=createPanelApi({fetchImpl:async()=>{throw Error('private details');}});
  assert.match(errorMessage(await failed.analytics()),/conexão/);
  let trigger;const timeout=createPanelApi({setTimer:cb=>{trigger=cb;return 1;},clearTimer:()=>{},fetchImpl:async(_,opts)=>new Promise((resolve,reject)=>{opts.signal.addEventListener('abort',()=>reject(Error('abort')));trigger();})});
  assert.match(errorMessage(await timeout.analytics()),/demorou/);
});

test('canonical panel delegates to v5 renderer and separates exact Feedback',()=>{
  const doc=dom(),ui=createPanelUI(doc);ui.analytics(report());const output=text(doc.getElementById('analytics-metrics'));
  assert.equal(doc.getElementById('analytics-metrics').children.length,4);
  assert.match(output,/Utilização.*Conversas iniciadas.*Divulgação bloqueada/);
  assert.match(output,/Fallback · 2026-Q4.*Conhecimento.*Feedback exato.*Avaliações positivas 2/);
  assert.match(output,/66,67% de 3 avaliações/);assert.doesNotMatch(output,/undefined|Mensagens totais/);
  assert.match(doc.getElementById('analytics-window').textContent,/2026-10.*estado atual/);
});
for(const code of ['not_published','not_consolidated','withheld_by_policy','insufficient_protected_evidence','classification_unavailable'])test(`canonical panel ${code} is never zero`,()=>{
  const doc=dom(),ui=createPanelUI(doc),data=report(0);
  data.utilization.conversations_started=state(code);data.utilization.question_intensity=state(code);data.conversation_fallback=state(code);data.knowledge_gaps=state(code);
  ui.analytics(data);assert.doesNotMatch(text(doc.getElementById('analytics-metrics')),/0%|undefined/);
  assert.equal(doc.getElementById('analytics-empty').textContent,'Sem avaliações no mês');
});
test('v4 payload is rejected without a historical fallback',async()=>{
  const calls=[],api=createPanelApi({fetchImpl:async path=>{calls.push(path);return reply({definitions_version:4,quality:{feedback:{total:99}}});}});
  assert.equal((await api.analytics()).ok,false);assert.equal(calls.length,1);assert.match(calls[0],/analytics\/cohorts/);
  const doc=dom();createPanelUI(doc).analytics({definitions_version:4,quality:{feedback:{total:99}}});
  assert.equal(doc.getElementById('analytics-metrics').children.length,0);
  assert.match(doc.getElementById('analytics-publication').textContent,/indisponível/);
});
test('a 503 clears previous data and makes exactly one v5 request',async()=>{
  const paths=[],api=createPanelApi({fetchImpl:async path=>{paths.push(path);return reply({},503);}});
  const {panel,events}=setup(()=>api.analytics());await panel.select('analytics');
  assert.equal(panel.state.analytics,null);assert.deepEqual(paths,['/api/institution/analytics/cohorts/?']);
  assert.ok(events.some(e=>e[0]==='error'&&e[2]));
});

test('rendering retains month/form focus and uses safe text',()=>{
  const doc=dom(),ui=createPanelUI(doc),control=doc.getElementById('analytics-month'),form=doc.getElementById('analytics-filters');doc.activeElement=control;
  ui.loading('analytics',true);ui.analytics(null);ui.analytics(report());
  assert.equal(doc.getElementById('analytics-metrics').attributes['aria-busy'],'true');
  assert.equal(doc.activeElement,control);assert.equal(doc.getElementById('analytics-filters'),form);
});

test('template contains only a month filter and documents semantics and partial coverage',async()=>{
  const template=await readFile(new URL('../../apps/web/templates/web/panel.html',import.meta.url),'utf8');
  assert.match(template,/for="analytics-month"/);assert.match(template,/Feedback é voluntário/);assert.match(template,/denominador/);assert.match(template,/cobertura parcial/);assert.match(template,/validação independente/);assert.match(template,/aprovação explícita/);assert.match(template,/não significa ausência de lacunas/);
  for(const old of ['analytics-period','analytics-assistant','analytics-start','analytics-end'])assert.equal(template.includes(old),false);
  assert.match(template,/id="feedback-assistant"/);
});

test('rejected stale request cannot overwrite newer month with a network error',async()=>{
  const old=deferred();let count=0;const {panel,events}=setup(async()=>++count===1?old.promise:ok(report(4)));
  const previous=panel.select('analytics');await panel.filter('analytics',{month:'2026-09'});old.reject(Error('PRIVATE'));await previous;
  assert.equal(panel.state.analytics.feedback.total,4);assert.equal(events.filter(e=>e[0]==='error'&&e[2]).length,0);
});

test('zero positive votes is 0%, no evaluations is undefined',()=>{
  const doc=dom(),ui=createPanelUI(doc);ui.analytics(report(1));assert.match(text(doc.getElementById('analytics-metrics')),/0% de 1 avaliações/);
  ui.analytics(report(0));assert.doesNotMatch(text(doc.getElementById('analytics-metrics')),/0%/);
});


test('N1 methodology and Conversation boundary remain explicit',async()=>{
  const template=await readFile(new URL('../../apps/web/templates/web/panel.html',import.meta.url),'utf8');
  const methodology=template.match(/<p id="analytics-themes">([^<]+)<\/p>/)[1];
  assert.match(methodology,/classificações válidas capturadas/);assert.match(methodology,/cobertura parcial de processamento/);
  assert.match(methodology,/ausência de temas não significa ausência de perguntas/);
  assert.match(template,/unidade Conversation/);assert.match(template,/não uma pessoa/);assert.match(template,/Feedback apresenta dados exatos/);
  assert.match(template,/Intervalos e estados não permitem acesso a dados brutos/);
});
test('unpublished v5 keeps exact Feedback and no retry or publication action',async()=>{
  const doc=dom(),ui=createPanelUI(doc),data=report();
  data.utilization.conversations_started=state('not_published');data.conversation_fallback=state('not_published');ui.analytics(data);
  const cards=text(doc.getElementById('analytics-metrics'));assert.match(cards,/Publicação pendente/);assert.match(cards,/Avaliações recebidas 3/);
  const {panel,calls}=setup(async()=>ok(data));await panel.start('analytics');assert.equal(calls.length,1);
  const template=await readFile(new URL('../../apps/web/templates/web/panel.html',import.meta.url),'utf8');assert.doesNotMatch(template,/id="analytics-publish"|data-publish/);
  ui.analytics(null);assert.equal(doc.getElementById('analytics-metrics').children.length,0);assert.equal(doc.getElementById('analytics-publication').textContent,'');
});
