import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {createPanelApi, errorMessage} from '../../apps/web/static/web/js/panel/api.js';
import {createPanelController} from '../../apps/web/static/web/js/panel/controller.js';
import {createPanelUI} from '../../apps/web/static/web/js/panel/render.js';
const report = (total=3) => ({definitions_version:3,window:{start:'2026-10-03T00:00:00Z',end_exclusive:'2026-11-02T00:00:00Z',timezone:'UTC'},scope:{assistant_id:null},feedback:{total,positive:total?total-1:0,negative:total?1:0,positive_rate:total?Math.round((total-1)/total*10000)/10000:null,negative_rate:total?Math.round(1/total*10000)/10000:null}});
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
  const doc={activeElement:null,createElement:make,getElementById(id){if(!nodes.has(id))nodes.set(id,make('div'));return nodes.get(id);},querySelectorAll:()=>[]};
  return doc;
}
const text=node=>[node.textContent,...node.children.map(text)].join(' ');

test('Analytics API sends only allowed relative query parameters with session credentials',async()=>{
  const calls=[],api=createPanelApi({fetchImpl:async(...args)=>{calls.push(args);return reply(report());}});
  await api.analytics();await api.analytics({period:'7d',assistant:12,page:9,institution_id:2});
  await api.analytics({period:'90d'});await api.analytics({period:'custom',start:'2024-02-29',end:'2024-03-01',assistant:12});
  assert.deepEqual(calls.map(c=>c[0]),['/api/institution/analytics/?period=30d','/api/institution/analytics/?period=7d&assistant=12','/api/institution/analytics/?period=90d','/api/institution/analytics/?start=2024-02-29&end=2024-03-01&assistant=12']);
  for(const [,opts] of calls){assert.equal(opts.method,'GET');assert.equal(opts.credentials,'same-origin');assert.equal(opts.headers.Authorization,undefined);assert.equal(opts.body,undefined);}
});

test('Analytics navigation, period and Assistant filtering preserve one window per result',async()=>{
  const {panel,calls,events}=setup();await panel.start('analytics');
  assert.equal(panel.state.section,'analytics');assert.deepEqual(calls[0],{period:'30d',assistant:'',start:'',end:''});
  await panel.filter('analytics',{period:'7d',assistant:'12'});await panel.refresh();
  assert.equal(calls.at(-1).period,'7d');assert.equal(calls.at(-1).assistant,'12');assert.equal('page' in calls.at(-1),false);
  assert.ok(events.some(e=>e[0]==='section'&&e[1]==='analytics'));
  assert.ok(events.some(e=>e[0]==='loading'&&e[1]==='analytics'&&e[2]===true));
  assert.equal(panel.state.analytics.feedback.total,3);
});

test('newer Analytics result wins and stale errors cannot replace it',{timeout:2000},async()=>{
  const old=deferred();let count=0;
  const {panel,events}=setup(async()=>++count===1?old.promise:ok(report(0)));
  const first=panel.select('analytics');await panel.filter('analytics',{period:'90d',assistant:'7'});
  old.resolve({ok:false,status:403});await first;
  assert.equal(panel.state.analytics.feedback.total,0);
  assert.equal(events.filter(e=>e[0]==='error'&&e[2].includes('Acesso negado')).length,0);
});

test('custom filter drafts discard pending results before an incomplete range is submitted',{timeout:2000},async()=>{
  const pending=deferred();const {panel,calls}=setup(()=>pending.promise);
  const first=panel.select('analytics');panel.analyticsDraft({period:'custom',assistant:'12',start:'2024-02-29',end:''});
  pending.resolve(ok(report()));await first;
  assert.equal(calls.length,1);assert.equal(panel.state.analytics,null);
  assert.equal(panel.state.filters.analytics.period,'custom');
});

test('identical in-flight Analytics queries share a request and do not poll',{timeout:2000},async()=>{
  const pending=deferred(),{panel,calls,events}=setup(()=>pending.promise);
  const first=panel.select('analytics'),second=panel.refresh();assert.equal(calls.length,1);
  pending.resolve(ok(report()));await Promise.all([first,second]);
  assert.equal(events.filter(e=>e[0]==='analytics'&&e[1]!==null).length,1);
  assert.equal(calls.length,1);
});

test('leave-and-return Analytics rejects results from the previous section visit',{timeout:2000},async()=>{
  const old=deferred();let count=0;const {panel}=setup(async()=>++count===1?old.promise:ok(report(0)));
  const first=panel.select('analytics');await panel.select('visao-geral');
  const returned=panel.select('analytics'); // Reuse the query with the new visit's version.
  old.resolve(ok(report()));await Promise.all([first,returned]);
  assert.equal(panel.state.section,'analytics');
});

for(const status of [400,401,403,404,429,500])test(`Analytics ${status} uses safe errors and clears previous figures`,async()=>{
  const api=createPanelApi({fetchImpl:async()=>reply({start:['<script>private traceback</script>'],detail:'SECRET'},status)});
  const result=await api.analytics({period:'custom',start:'bad',end:'bad'});
  assert.equal(result.ok,false);assert.equal(result.status,status);
  assert.doesNotMatch(errorMessage(result),/script|SECRET|traceback/);
  if(status===400)assert.match(errorMessage(result),/data inicial/);
  const {panel,events}=setup(async()=>result);await panel.select('analytics');
  assert.equal(panel.state.analytics,null);assert.ok(events.some(e=>e[0]==='analytics'&&e[1]===null));
  assert.ok(events.some(e=>e[0]==='error'&&e[1]==='analytics'&&e[2]));
});

test('Analytics network and timeout failures are explained without retries',async()=>{
  const failed=createPanelApi({fetchImpl:async()=>{throw Error('private details');}});
  assert.match(errorMessage(await failed.analytics()),/conexão/);
  let trigger;const timeout=createPanelApi({setTimer:cb=>{trigger=cb;return 1;},clearTimer:()=>{},fetchImpl:async(_,opts)=>new Promise((resolve,reject)=>{opts.signal.addEventListener('abort',()=>reject(Error('abort')));trigger();})});
  assert.match(errorMessage(await timeout.analytics()),/demorou/);
});

test('restricted Analytics displays only received Feedback, with no hidden usage or drilldown',()=>{
  const doc=dom(),ui=createPanelUI(doc);ui.analytics(report());
  const rendered=text(doc.getElementById('analytics-metrics'));
  assert.equal(doc.getElementById('analytics-metrics').children.length,5);
  assert.match(rendered,/Avaliações recebidas 3/);assert.match(rendered,/Avaliações positivas 2/);assert.match(rendered,/Avaliações negativas 1/);
  assert.match(rendered,/66,67% de 3 avaliações/);assert.match(rendered,/33,33% de 3 avaliações/);
  const all=node=>[node,...node.children.flatMap(all)];
  assert.equal(all(doc.getElementById('analytics-metrics')).filter(n=>n.tagName==='ARTICLE').length,5);
  assert.equal(all(doc.getElementById('analytics-metrics')).some(n=>n.tagName==='A'),false);
  assert.doesNotMatch(rendered,/Utilização|Conversas iniciadas|Mensagens totais|Perguntas enviadas|Respostas do assistente|Conhecimento|fallback|CPF|external_user_id|conversation_id|message_id|undefined/);
  assert.match(doc.getElementById('analytics-window').textContent,/UTC:.*fim exclusivo/);
});

test('no Feedback displays zero total, undefined percentages and an explicit empty state',()=>{
  const doc=dom(),ui=createPanelUI(doc);ui.analytics(report(0));
  const rendered=text(doc.getElementById('analytics-metrics'));
  assert.match(rendered,/Avaliações recebidas 0/);assert.match(rendered,/—/);assert.doesNotMatch(rendered,/0%/);
  assert.equal(doc.getElementById('analytics-empty').textContent,'Sem avaliações no período');
});

test('rendering and loading preserve filters, active focus and safe text',()=>{
  const doc=dom(),ui=createPanelUI(doc),form=doc.getElementById('analytics-filters'),control=doc.getElementById('analytics-assistant');
  doc.activeElement=control;ui.loading('analytics',true);ui.analytics(null);ui.error('analytics','Falhou');
  assert.equal(doc.getElementById('analytics-metrics').attributes['aria-busy'],'true');
  const data=report(0);data.feedback.total='<img src=x onerror=alert(1)>';ui.analytics(data);
  assert.match(text(doc.getElementById('analytics-metrics')),/<img src=x onerror=alert\(1\)>/);
  assert.equal(doc.getElementById('analytics-filters'),form);assert.equal(doc.activeElement,control);
  assert.equal(doc.getElementById('analytics-metrics').children.some(n=>n.tagName==='IMG'),false);
});

test('Analytics template explains privacy, voluntary Feedback and current-state ratings',async()=>{
  const template=await readFile(new URL('../../apps/web/templates/web/panel.html',import.meta.url),'utf8');
  assert.match(template,/href="#analytics"/);assert.match(template,/Por privacidade, as métricas de atividade das conversas não estão disponíveis neste painel/);
  assert.match(template,/Temas específicos das lacunas de conhecimento ainda não estão disponíveis/);
  assert.match(template,/Feedback é voluntário/);assert.match(template,/denominador/);assert.match(template,/não há histórico de mudanças de votos/);
  for(const control of ['analytics-period','analytics-assistant','analytics-start','analytics-end'])assert.ok(template.includes(`for="${control}"`));
});


test('displayed 30d Feedback clears for incomplete custom drafts and delayed 30d cannot overwrite the valid range',{timeout:2000},async()=>{
  const doc=dom(),realUI=createPanelUI(doc),ui=new Proxy(realUI,{get:(target,key)=>target[key]||(()=>{})});
  const old=deferred(),latest=deferred(),calls=[];
  const api={analytics:filters=>{calls.push(filters);return calls.length===1?Promise.resolve(ok(report())):calls.length===2?old.promise:latest.promise;}};
  const panel=createPanelController({api,ui});
  await panel.select('analytics');assert.match(text(doc.getElementById('analytics-metrics')),/Avaliações recebidas 3/);
  const previous=panel.refresh();assert.equal(calls[1].period,'30d');
  panel.analyticsDraft({period:'custom',assistant:'12',start:'',end:''});
  assert.equal(doc.getElementById('analytics-metrics').children.length,0);
  panel.analyticsDraft({period:'custom',assistant:'12',start:'2024-02-29',end:''});
  assert.equal(doc.getElementById('analytics-metrics').children.length,0);assert.equal(panel.state.analytics,null);
  assert.equal(calls.length,2); // Editing an incomplete draft makes no extra request.
  const current=panel.filter('analytics',{period:'custom',assistant:'12',start:'2024-02-29',end:'2024-03-01'});
  assert.equal(calls.length,3);assert.equal(calls[2].end,'2024-03-01');assert.equal(calls[2].assistant,'12');
  const selected=report(0);selected.window={start:'2024-02-29T00:00:00Z',end_exclusive:'2024-03-02T00:00:00Z',timezone:'UTC'};
  latest.resolve(ok(selected));await current;
  assert.match(text(doc.getElementById('analytics-metrics')),/Avaliações recebidas 0/);
  old.resolve(ok(report(99)));await previous;
  assert.doesNotMatch(text(doc.getElementById('analytics-metrics')),/Avaliações recebidas 99/);
  assert.equal(panel.state.filters.analytics.period,'custom');
  assert.match(doc.getElementById('analytics-window').textContent,/2024-02-29/);
});

test('unexpected legacy usage data is never rendered as visible or hidden cards',()=>{
  const doc=dom(),ui=createPanelUI(doc),data=report();
  data.conversations={started:928374};data.messages={total:192837,user:92836,assistant:100001};
  data.knowledge={fallback_count:928374,fallback_rate:0.9283,insufficient_context_count:928374};
  data.question_text='CPF 123...';data.external_user_id='PRIVATE OWNER';ui.analytics(data);
  const output=text(doc.getElementById('analytics-metrics'));
  assert.doesNotMatch(output,/928374|192837|92836|100001|92,83|CPF|PRIVATE OWNER|fallback|Conhecimento|Conversas|Messages/);
  assert.equal(doc.getElementById('analytics-metrics').children.length,5);
});

test('Assistant changes while pending cannot restore old-scope Feedback',{timeout:2000},async()=>{
  const doc=dom(),realUI=createPanelUI(doc),ui=new Proxy(realUI,{get:(target,key)=>target[key]||(()=>{})});
  const old=deferred(),latest=deferred(),calls=[];
  const api={analytics:filters=>{calls.push(filters);return calls.length===1?old.promise:latest.promise;}};
  const panel=createPanelController({api,ui});
  const initial=panel.select('analytics');
  panel.analyticsDraft({period:'30d',assistant:'12'});
  const selected=panel.filter('analytics',{period:'30d',assistant:'12'});
  assert.equal(doc.getElementById('analytics-metrics').children.length,0);
  const result=report(4);result.scope.assistant_id=12;
  latest.resolve(ok(result));await selected;
  old.resolve(ok(report(99)));await initial;
  assert.equal(panel.state.analytics.scope.assistant_id,12);
  assert.match(text(doc.getElementById('analytics-metrics')),/75% de 4 avaliações/);
  assert.doesNotMatch(text(doc.getElementById('analytics-metrics')),/99 avaliações/);
});

test('invalid complete custom ranges show validation, then preset reset displays a fresh empty state',{timeout:2000},async()=>{
  const doc=dom(),realUI=createPanelUI(doc),ui=new Proxy(realUI,{get:(target,key)=>target[key]||(()=>{})});
  const pending=deferred(),calls=[];
  const api={analytics:filters=>{calls.push(filters);return calls.length===1?Promise.resolve(ok(report())):calls.length===2?Promise.resolve({ok:false,status:400,fields:['start']}):pending.promise;}};
  const panel=createPanelController({api,ui});await panel.select('analytics');
  panel.analyticsDraft({period:'custom',start:'2024-03-01',end:'2024-02-29'});
  await panel.filter('analytics',{period:'custom',start:'2024-03-01',end:'2024-02-29'});
  assert.equal(panel.state.analytics,null);assert.equal(doc.getElementById('analytics-metrics').children.length,0);
  assert.match(doc.getElementById('analytics-error').textContent,/data inicial/);
  assert.equal(doc.getElementById('analytics-empty').textContent,'');assert.equal(doc.getElementById('analytics-loading').textContent,'');
  panel.analyticsDraft({period:'7d',assistant:''});
  const reset=panel.filter('analytics',{period:'7d',assistant:''});
  assert.match(doc.getElementById('analytics-loading').textContent,/Carregando/);
  assert.equal(doc.getElementById('analytics-empty').textContent,'');
  pending.resolve(ok(report(0)));await reset;
  assert.equal(calls[2].period,'7d');assert.equal(calls[2].start,'');assert.equal(calls[2].end,'');
  assert.equal(doc.getElementById('analytics-error').textContent,'');assert.equal(doc.getElementById('analytics-loading').textContent,'');
  assert.equal(doc.getElementById('analytics-empty').textContent,'Sem avaliações no período');
  assert.doesNotMatch(text(doc.getElementById('analytics-metrics')),/0%|fallback|Mensagens|Conversas/);
});

test('received zero positive votes is 0%, while no evaluations is undefined',()=>{
  const doc=dom(),ui=createPanelUI(doc);ui.analytics(report(1));
  assert.match(text(doc.getElementById('analytics-metrics')),/0% de 1 avaliações/);
  ui.analytics(report(0));const output=text(doc.getElementById('analytics-metrics'));
  assert.match(output,/—/);assert.doesNotMatch(output,/0%/);
});


test('already displayed Feedback is invalidated immediately by a start-only custom draft',{timeout:2000},async()=>{
  const doc=dom(),realUI=createPanelUI(doc),ui=new Proxy(realUI,{get:(target,key)=>target[key]||(()=>{})});
  let requests=0;const panel=createPanelController({api:{analytics:async()=>{requests++;return ok(report());}},ui});
  await panel.select('analytics');assert.equal(doc.getElementById('analytics-metrics').children.length,5);
  panel.analyticsDraft({period:'custom',start:'',end:''});
  assert.equal(panel.state.analytics,null);assert.equal(doc.getElementById('analytics-metrics').children.length,0);
  panel.analyticsDraft({period:'custom',start:'2024-02-29',end:''});
  assert.equal(requests,1);assert.equal(doc.getElementById('analytics-window').textContent,'');
  assert.equal(doc.getElementById('analytics-empty').textContent,'');assert.equal(doc.getElementById('analytics-error').textContent,'');
});


test('a rejected old request cannot replace the latest Assistant result with an error',{timeout:2000},async()=>{
  const old=deferred();let requests=0;
  const {panel,events}=setup(async()=>++requests===1?old.promise:ok(report(4)));
  const previous=panel.select('analytics');
  await panel.filter('analytics',{period:'7d',assistant:'12'});
  old.reject(Error('PRIVATE delayed network failure'));await previous;
  assert.equal(panel.state.analytics.feedback.total,4);assert.equal(panel.state.filters.analytics.assistant,'12');
  assert.equal(events.filter(e=>e[0]==='error' && e[1]==='analytics' && e[2]).length,0);
});
