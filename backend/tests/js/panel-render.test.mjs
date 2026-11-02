import test from 'node:test';
import assert from 'node:assert/strict';
import {element, processingErrors, reasons, createPanelUI} from '../../apps/web/static/web/js/panel/render.js';
function dom() {
  const ids = new Map();
  const make = tag => ({tagName: tag.toUpperCase(), children: [], dataset: {}, attributes: {}, textContent:'', value:'',
    set innerHTML(_) {throw Error('HTML injection is forbidden');},
    setAttribute(name,value) {this.attributes[name]=value; if(name==='id') {this.id=value; ids.set(value,this);} if(name.startsWith('data-')) this.dataset[name.slice(5).replace(/-([a-z])/g,(_,c)=>c.toUpperCase())]=value;},
    addEventListener() {}, append(...items) {this.children.push(...items);}, replaceChildren(...items) {this.children=[...items];}, contains(node) {return this===node || this.children.some(n=>n.contains(node));}, querySelectorAll(){return [];},
  });
  const doc = {activeElement:null, createElement:make, getElementById(id) {if(!ids.has(id)) {const node=make('div');node.id=id;ids.set(id,node);} return ids.get(id);}, querySelectorAll:()=>[]};
  return {doc,ids};
}
const text = node => [node.textContent,...node.children.map(text)].join(' ');

test('malicious names and comments are text, and Feedback cards never render private identifiers',()=>{
  const {doc}=dom(), ui=createPanelUI(doc), malicious='<script>steal()</script>';
  const state={filters:{feedbacks:{page:1}}};
  ui.list('feedbacks',{results:[{id:1,rating:'negative',assistant:{name:malicious},comment:malicious,channel:'chat',created_at:'2026-01-01',message:92834,external_user_id:'SECRET'}],count:1,next:null},state);
  const output=text(doc.getElementById('feedbacks-list'));
  assert.ok(output.includes(malicious));assert.doesNotMatch(output,/92834|SECRET|system_prompt/);
  assert.equal(doc.getElementById('feedbacks-list').children[0].children.some(n=>n.tagName==='SCRIPT'),false);
});

test('safe processing states and known errors are Portuguese with no diagnostic interpolation',()=>{
  assert.match(reasons.ready_without_chunks,/Documento pronto, mas sem trechos indexados/);
  assert.match(reasons.potentially_stuck,/não comprova falha/);
  for(const code of ['corrupted_file','encrypted_file','invalid_encoding','unsupported_format','no_extractable_text','file_missing','storage_unavailable','internal_error']) assert.ok(processingErrors[code]);
  const {doc}=dom(); const node=element(doc,'h3','<img onerror=alert(1)>'); assert.equal(node.textContent,'<img onerror=alert(1)>');
});

test('local errors update the persistent region without replacing forms or focus',()=>{
  const {doc}=dom(), ui=createPanelUI(doc), form=doc.getElementById('assistant-edit'), active=doc.createElement('textarea');
  doc.activeElement=active;
  ui.error('documentos','Falhou'); ui.notice('documentos','Concluído');
  assert.equal(doc.getElementById('assistant-edit'),form); assert.equal(doc.activeElement,active);
  assert.equal(doc.getElementById('documentos-error').textContent,'Falhou');
});

test('identical Feedback cards are reused on refresh instead of losing their DOM identity',()=>{
  const {doc}=dom(),ui=createPanelUI(doc), item={id:1,rating:'positive',assistant:{name:'A'},comment:'text',channel:'chat'};
  const page={results:[item],count:1,next:null},state={filters:{feedbacks:{page:1}}};
  ui.list('feedbacks',page,state);const node=doc.getElementById('feedbacks-list').children[0];
  ui.list('feedbacks',page,state);assert.equal(doc.getElementById('feedbacks-list').children[0],node);
});


test('summary renders operational counters without private activity figures',()=>{
  const {doc}=dom(),ui=createPanelUI(doc);
  ui.summary({assistants:{total:1,active:1,inactive:0},documents:{total:2,pending:1,ready:1},integrations:{total:0,active:0,inactive:0},feedback_30_days:{positive:1,negative:0,total:1},attention:[],stuck_after_minutes:30});
  const output=text(doc.getElementById('summary-metrics'));
  assert.match(output,/Assistentes/);assert.match(output,/Documentos/);assert.match(output,/Total 2/);
  assert.doesNotMatch(output,/Conversas|Messages|atividade|Widget|undefined/);
  assert.match(text(doc.getElementById('summary-attention')),/Nenhum item/);
  assert.equal('widget_disabled' in reasons,false);
});

test('Assistant form displays neutral Widget publication state and independent activity',()=>{
  const {doc}=dom(),ui=createPanelUI(doc),form=doc.getElementById('assistant-edit');
  form.elements=Object.fromEntries(['name','description','system_prompt','widget_primary_color','widget_greeting','is_active','widget_enabled','widget_allowed_origins'].map(name=>[name,{}]));
  for(const published of [false,true]){
    ui.assistantForm({id:1,name:'A',is_active:true,widget_enabled:published,widget_allowed_origins:['https://example.com']});
    assert.equal(doc.getElementById('assistant-widget-status').textContent,published?'Widget publicado':'Widget não publicado');
    assert.equal(form.elements.is_active.checked,true);assert.equal(form.elements.widget_enabled.checked,published);
    assert.equal(form.elements.widget_allowed_origins.value,'https://example.com');
  }
});
