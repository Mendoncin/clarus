import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {createPanelApi, errorMessage} from '../../apps/web/static/web/js/panel/api.js';
import {createPanelController} from '../../apps/web/static/web/js/panel/controller.js';
import {createPanelUI} from '../../apps/web/static/web/js/panel/render.js';
const state = name => ({state:name});
const report = (total=3) => ({definitions_version:4,policy_version:'v4-proposed-test',month:'2026-10',available_months:['2026-10','2026-09'],publication:state('withheld_by_policy'),utilization:{conversations_started:state('withheld_by_policy'),messages:state('withheld_by_policy')},quality:{feedback_semantics:'current_state_by_created_at',feedback:{total,positive:total?total-1:0,negative:total?1:0,positive_rate:total?Math.round((total-1)/total*10000)/10000:null,negative_rate:total?Math.round(1/total*10000)/10000:null},fallback:state('withheld_by_policy')},knowledge:{state:'withheld_by_policy',coverage:'partial',taxonomy_version:2,themes:[]}});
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
  assert.deepEqual(calls.map(c=>c[0]),['/api/institution/analytics/?','/api/institution/analytics/?month=2026-10']);
  for(const [,opts] of calls){assert.equal(opts.method,'GET');assert.equal(opts.credentials,'same-origin');assert.equal(opts.headers.Authorization,undefined);assert.equal(opts.body,undefined);}
});

test('month filtering and navigation preserve one result scope',async()=>{
  const {panel,calls,events}=setup();await panel.start('analytics');
  assert.deepEqual(calls[0],{month:''});await panel.filter('analytics',{month:'2026-09'});await panel.refresh();
  assert.equal(calls.at(-1).month,'2026-09');assert.equal('page' in calls.at(-1),false);
  assert.ok(events.some(e=>e[0]==='section'&&e[1]==='analytics'));
  assert.equal(panel.state.analytics.quality.feedback.total,3);
});

for(const result of [{ok:false,status:403},ok(report(99))])test('newer month wins over stale results/errors',async()=>{
  const old=deferred();let count=0;const {panel,events}=setup(async()=>++count===1?old.promise:ok(report(0)));
  const first=panel.select('analytics');await panel.filter('analytics',{month:'2026-09'});
  old.resolve(result);await first;assert.equal(panel.state.analytics.quality.feedback.total,0);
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

test('three groups preserve feedback and explicit protected states without drilldown',()=>{
  const doc=dom(),ui=createPanelUI(doc);ui.analytics(report());const rendered=text(doc.getElementById('analytics-metrics'));
  assert.equal(doc.getElementById('analytics-metrics').children.length,3);
  assert.match(rendered,/Utilização.*Conversas iniciadas.*Divulgação bloqueada/);assert.match(rendered,/Qualidade.*Avaliações positivas 2/);
  assert.match(rendered,/66,67% de 3 avaliações/);assert.match(rendered,/Tipos de lacunas recorrentes/);
  assert.doesNotMatch(rendered,/undefined|PRIVATE|conversation_id|message_id/);
  assert.match(doc.getElementById('analytics-window').textContent,/2026-10.*estado atual/);
});

for(const [code,label] of [['insufficient_data','Dados insuficientes'],['not_consolidated','Mês não consolidado'],['not_classified','Não classificado'],['withheld_by_policy','Divulgação bloqueada pela política']])test(`${code} never renders as zero`,()=>{
  const doc=dom(),ui=createPanelUI(doc),data=report(0);data.knowledge.state=code;
  if(code!=='not_classified')data.utilization.messages=state(code);
  ui.analytics(data);const output=text(doc.getElementById('analytics-metrics'));
  assert.match(output,new RegExp(label));assert.doesNotMatch(output,/0%/);
  assert.equal(doc.getElementById('analytics-empty').textContent,'Sem avaliações no mês');
});

test('approximate bands, mathematically explicit interval and controlled themes',()=>{
  const doc=dom(),ui=createPanelUI(doc),data=report();
  data.utilization.messages={state:'band',code:'100_249',approximate:true};
  data.quality.fallback={state:'interval',lower_percent:10,upper_percent:15,upper_inclusive:false,approximate:true};
  data.knowledge={state:'classified',themes:[{category:'deadlines',state:'recurring'},{category:'<script>PRIVATE</script>',state:'recurring'}]};
  ui.analytics(data);const output=text(doc.getElementById('analytics-metrics'));
  assert.match(output,/Aproximadamente 100–249/);assert.match(output,/\[10%,15%\)/);assert.match(output,/Prazos Recorrente/);assert.doesNotMatch(output,/PRIVATE|script/);
});

test('raw legacy metrics cannot enter cards, attributes or hidden state in rendering',()=>{
  const doc=dom(),ui=createPanelUI(doc),data=report();
  data.messages={total:192837,user:92836,assistant:100001};data.conversations={started:928374};
  data.utilization.messages={state:'band',count:192837};data.quality.fallback={count:12345,rate:.9283};data.question_text='CPF 123 PRIVATE';
  ui.analytics(data);const output=text(doc.getElementById('analytics-metrics'));
  assert.doesNotMatch(output,/192837|928374|100001|92836|12345|92,83|CPF|PRIVATE/);
});

test('rendering retains month/form focus and uses safe text',()=>{
  const doc=dom(),ui=createPanelUI(doc),control=doc.getElementById('analytics-month'),form=doc.getElementById('analytics-filters');doc.activeElement=control;
  ui.loading('analytics',true);ui.analytics(null);ui.analytics(report());
  assert.equal(doc.getElementById('analytics-metrics').attributes['aria-busy'],'true');
  assert.equal(doc.activeElement,control);assert.equal(doc.getElementById('analytics-filters'),form);
});

test('template contains only a month selector and documents semantics and partial coverage',async()=>{
  const template=await readFile(new URL('../../apps/web/templates/web/panel.html',import.meta.url),'utf8');
  assert.match(template,/for="analytics-month"/);assert.match(template,/Feedback é voluntário/);assert.match(template,/denominador/);assert.match(template,/cobertura parcial/);assert.match(template,/validação independente/);assert.match(template,/aprovação explícita/);assert.match(template,/não significa ausência de lacunas/);
  for(const old of ['analytics-period','analytics-assistant','analytics-start','analytics-end'])assert.equal(template.includes(old),false);
  assert.match(template,/id="feedback-assistant"/);
});

test('rejected stale request cannot overwrite newer month with a network error',async()=>{
  const old=deferred();let count=0;const {panel,events}=setup(async()=>++count===1?old.promise:ok(report(4)));
  const previous=panel.select('analytics');await panel.filter('analytics',{month:'2026-09'});old.reject(Error('PRIVATE'));await previous;
  assert.equal(panel.state.analytics.quality.feedback.total,4);assert.equal(events.filter(e=>e[0]==='error'&&e[2]).length,0);
});

test('zero positive votes is 0%, no evaluations is undefined',()=>{
  const doc=dom(),ui=createPanelUI(doc);ui.analytics(report(1));assert.match(text(doc.getElementById('analytics-metrics')),/0% de 1 avaliações/);
  ui.analytics(report(0));assert.doesNotMatch(text(doc.getElementById('analytics-metrics')),/0%/);
});


test('N1 methodology is fixed across classified, insufficient and unavailable reports',async()=>{
  const template=await readFile(new URL('../../apps/web/templates/web/panel.html',import.meta.url),'utf8');
  const methodology=template.match(/<p id="analytics-themes">([^<]+)<\/p>/)[1];
  assert.match(methodology,/classificações válidas capturadas/);
  assert.match(methodology,/cobertura parcial de processamento/);
  assert.match(methodology,/ausência de temas não significa ausência de perguntas/);
  assert.doesNotMatch(methodology,/falha|erro|completude garantida|cobertura completa/i);
  const doc=dom(),ui=createPanelUI(doc);
  for(const state of ['classified','insufficient_data','not_classified','withheld_by_policy']){
    const data=report();data.knowledge={state,coverage:'partial',taxonomy_version:2,themes:[]};
    ui.analytics(data);
    assert.equal(doc.getElementById('analytics-metrics').children.length,3);
  }
});

test('unpublished month retains live Feedback and hides even stale protected values',()=>{
  const doc=dom(),ui=createPanelUI(doc),data=report();
  data.publication=state('not_published');
  data.utilization.messages={state:'band',code:'100_249',approximate:true};
  data.quality.fallback={state:'interval',lower_percent:10,upper_percent:15,approximate:true};
  data.knowledge={state:'classified',themes:[{category:'deadlines',state:'recurring'}]};
  ui.analytics(data);
  const cards=text(doc.getElementById('analytics-metrics'));
  assert.equal(doc.getElementById('analytics-metrics').children.length,3);
  assert.match(cards,/Publicação pendente/);assert.match(cards,/Avaliações recebidas 3/);
  assert.doesNotMatch(cards,/100–249|10%|Prazos|Recorrente/);
  assert.match(doc.getElementById('analytics-publication').textContent,/operação Clarus/);
  ui.analytics(null);
  assert.equal(doc.getElementById('analytics-publication').textContent,'');
  assert.equal(doc.getElementById('analytics-metrics').children.length,0);
});

test('pending publication is a consultation result with no retry or publish action',async()=>{
  const data=report();data.publication=state('not_published');
  const {panel,calls}=setup(async()=>ok(data));
  await panel.start('analytics');
  assert.equal(calls.length,1);assert.equal(panel.state.analytics.publication.state,'not_published');
  const template=await readFile(new URL('../../apps/web/templates/web/panel.html',import.meta.url),'utf8');
  assert.match(template,/id="analytics-publication" role="status" aria-live="polite"/);
  assert.doesNotMatch(template,/id="analytics-publish"|data-publish/);
});
