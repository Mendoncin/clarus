import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {createPanelApi, errorMessage} from '../../apps/web/static/web/js/panel/api.js';
import {createPanelController} from '../../apps/web/static/web/js/panel/controller.js';
import {createPanelUI} from '../../apps/web/static/web/js/panel/render.js';
const report = (total=3) => ({definitions_version:1,window:{start:'2026-10-03T00:00:00Z',end_exclusive:'2026-11-02T00:00:00Z',timezone:'UTC'},scope:{assistant_id:null},feedback:{total,positive:total?2:0,negative:total?1:0,positive_rate:total?0.6667:null,negative_rate:total?0.3333:null}});
const ok = data => ({ok:true,data});
const reply = (data={},status=200) => ({ok:status<400,status,json:async()=>data});
const deferred = () => {let resolve;const promise=new Promise(r=>{resolve=r;});return {promise,resolve};};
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
  const doc={activeElement:null,createElement:make,getElementById(id){if(!nodes.has(id))nodes.set(id,make('div'));return nodes.get(id);}};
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

test('newer Analytics result wins and stale errors cannot replace it',async()=>{
  const old=deferred();let count=0;
  const {panel,events}=setup(async()=>++count===1?old.promise:ok(report(0)));
  const first=panel.select('analytics');await panel.filter('analytics',{period:'90d',assistant:'7'});
  old.resolve({ok:false,status:403});await first;
  assert.equal(panel.state.analytics.feedback.total,0);
  assert.equal(events.filter(e=>e[0]==='error'&&e[2].includes('Acesso negado')).length,0);
});

test('custom filter drafts discard pending results before an incomplete range is submitted',async()=>{
  const pending=deferred();const {panel,calls}=setup(()=>pending.promise);
  const first=panel.select('analytics');panel.analyticsDraft({period:'custom',assistant:'12',start:'2024-02-29',end:''});
  pending.resolve(ok(report()));await first;
  assert.equal(calls.length,1);assert.equal(panel.state.analytics,null);
  assert.equal(panel.state.filters.analytics.period,'custom');
});

test('identical in-flight Analytics queries share a request and do not poll',async()=>{
  const pending=deferred(),{panel,calls,events}=setup(()=>pending.promise);
  const first=panel.select('analytics'),second=panel.refresh();assert.equal(calls.length,1);
  pending.resolve(ok(report()));await Promise.all([first,second]);
  assert.equal(events.filter(e=>e[0]==='analytics'&&e[1]!==null).length,1);
  assert.equal(calls.length,1);
});

test('leave-and-return Analytics rejects results from the previous section visit',async()=>{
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

test('Analytics displays Feedback totals, denominator, UTC and no forbidden cards',()=>{
  const doc=dom(),ui=createPanelUI(doc);ui.analytics(report());
  const rendered=text(doc.getElementById('analytics-metrics'));
  assert.equal(doc.getElementById('analytics-metrics').children.length,5);
  assert.match(rendered,/Total de avaliações 3/);assert.match(rendered,/Avaliações positivas 2/);assert.match(rendered,/Avaliações negativas 1/);
  assert.match(rendered,/66,67% de 3 avaliações/);assert.match(rendered,/33,33% de 3 avaliações/);
  assert.doesNotMatch(rendered,/Conversas|Messages|fallback|usuários|undefined/);
  assert.match(doc.getElementById('analytics-window').textContent,/UTC:.*fim exclusivo/);
});

test('no Feedback displays zero total, undefined percentages and an explicit empty state',()=>{
  const doc=dom(),ui=createPanelUI(doc);ui.analytics(report(0));
  const rendered=text(doc.getElementById('analytics-metrics'));
  assert.match(rendered,/Total de avaliações 0/);assert.match(rendered,/—/);assert.doesNotMatch(rendered,/0%/);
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
  assert.match(template,/href="#analytics"/);assert.match(template,/Por privacidade, este painel não apresenta estatísticas/);
  assert.match(template,/Feedback é voluntário/);assert.match(template,/denominador/);assert.match(template,/não há histórico de mudanças de votos/);
  for(const control of ['analytics-period','analytics-assistant','analytics-start','analytics-end'])assert.ok(template.includes(`for="${control}"`));
});
