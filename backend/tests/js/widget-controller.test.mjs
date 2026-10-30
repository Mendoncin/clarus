import test from 'node:test';
import assert from 'node:assert/strict';
import { createController } from '../../apps/widget/static/widget/js/controller.js';
import { credentialStorage } from '../../apps/widget/static/widget/js/state.js';
const token='a'.repeat(43); const credential={token,expires_at:'2099-01-01T00:00:00Z'};
const msg=(id,role='user')=>({id,role,content:'Q',sources:[]});
const ok=(data)=>({ok:true,data});
function fixture(initial=null){
  let stored=initial;const calls=[];
  const storage={read:()=>stored,write:v=>{stored=v;},clear:()=>{stored=null;}};
  const api={createSession:async()=>{calls.push('create');return ok(credential);},sendMessage:async(t,content)=>{calls.push(['send',t,content]);return ok({status:'answered',user_message:msg(1),assistant_message:msg(2,'assistant')});},getMessages:async(t,p)=>{calls.push(['history',p]);return ok({count:0,results:[]});}};
  const notices=[];const controller=createController({api,storage,now:()=>Date.parse('2026-10-30'),notifyParent:m=>notices.push(m)});
  return {controller,api,storage,calls,notices,get stored(){return stored;}};
}
test('render/open/greeting creates no session; first valid send creates exactly once',async()=>{
  const f=fixture();await f.controller.init();f.controller.setOpen(true);assert.deepEqual(f.calls,[]);
  await f.controller.send('  ');assert.deepEqual(f.calls,[]);
  await f.controller.send(' Q ');assert.deepEqual(f.calls,['create',['send',token,' Q ']]);assert.deepEqual(f.stored,credential);
  await f.controller.send('Next');assert.equal(f.calls.filter(c=>c==='create').length,1);
  assert.deepEqual(Object.keys(f.notices[0]).sort(),['source','state','type']);
});
test('one pending first send blocks duplicate creation and submission',async()=>{
  const f=fixture();let resolve;
  f.api.createSession=()=>{f.calls.push('create');return new Promise(r=>{resolve=r;});};
  const first=f.controller.send('Q');await f.controller.send('Q');assert.deepEqual(f.calls,['create']);
  resolve(ok(credential));await first;assert.equal(f.calls.length,2);assert.equal(f.controller.state.sending,false);
});
test('storage persists when available and falls back to memory when denied',()=>{
  const data=new Map();const store={getItem:k=>data.get(k),setItem:(k,v)=>data.set(k,v),removeItem:k=>data.delete(k)};
  const s=credentialStorage('uuid',()=>store);s.write(credential);assert.deepEqual(s.read(),credential);assert.ok(data.has('clarus-widget:uuid'));s.clear();assert.equal(s.read(),null);
  const denied=credentialStorage('uuid',()=>{throw Error('denied');});denied.write(credential);assert.deepEqual(denied.read(),credential);denied.clear();assert.equal(denied.read(),null);
});
test('restored history uses retained token and reconciles IDs',async()=>{
  const f=fixture(credential);f.api.getMessages=async()=>ok({count:2,results:[msg(2,'assistant'),msg(1)]});
  await f.controller.init();await f.controller.refresh();assert.deepEqual(f.controller.state.messages.map(m=>m.id),[1,2]);assert.equal(f.controller.state.credential.token,token);
});
test('expired or invalid session is cleared; new conversation requires deliberate action',async()=>{
  const f=fixture({...credential,expires_at:'2000-01-01'});await f.controller.init();assert.equal(f.stored,null);assert.ok(f.controller.state.ended);
  await f.controller.send('Q');assert.deepEqual(f.calls,[]);f.controller.newConversation();await f.controller.send('Q');assert.equal(f.calls[0],'create');
  const g=fixture(credential);g.api.sendMessage=async()=>({ok:false,kind:'authentication',status:401});await g.controller.init();await g.controller.send('Q');
  assert.equal(g.stored,null);assert.ok(g.controller.state.ended);assert.equal(g.controller.state.draft,'Q');assert.ok(!g.calls.includes('create'));
});
for(const [kind,status] of [['network',0],['timeout',0],['technical',500],['technical',502],['technical',503],['unexpected',201]]) {
  test(`uncertain session creation ${kind}/${status} never repeats or sends`,async()=>{
    const f=fixture();f.api.createSession=async()=>{f.calls.push('create');return {ok:false,kind,status};};
    await f.controller.send('Q');await f.controller.send('Q');assert.deepEqual(f.calls,['create']);assert.equal(f.controller.state.draft,'Q');assert.ok(f.controller.state.creationUncertain);assert.match(f.controller.state.error,/pode ter sido criada/);
    f.controller.newConversation();await f.controller.send('Q');assert.deepEqual(f.calls,['create','create']);
  });
  test(`uncertain message ${kind}/${status} refreshes history and never resends`,async()=>{
    const f=fixture(credential);let sends=0;f.api.sendMessage=async()=>{sends++;return {ok:false,kind,status};};
    f.api.getMessages=async()=>ok({count:1,results:[msg(8)]});await f.controller.init();await f.controller.send('Q');
    assert.equal(sends,1);assert.equal(f.controller.state.draft,'Q');assert.deepEqual(f.controller.state.messages.map(m=>m.id),[8]);assert.match(f.controller.state.error,/pode ter sido registrada/);
  });
}
test('429 shows Retry-After without retry and 404 becomes unavailable',async()=>{
  const f=fixture(credential);await f.controller.init();f.api.sendMessage=async()=>({ok:false,kind:'throttled',retryAfter:20});await f.controller.send('Q');assert.match(f.controller.state.error,/20 segundos/);
  f.api.sendMessage=async()=>({ok:false,kind:'unavailable'});await f.controller.send('Q');assert.ok(f.controller.state.unavailable);
});
test('insufficient context renders as a normal persisted answer',async()=>{
  const f=fixture();f.api.sendMessage=async()=>ok({status:'insufficient_context',user_message:msg(1),assistant_message:{...msg(2,'assistant'),content:'Não encontrei informação suficiente na documentação disponível.'}});
  await f.controller.send('Q');assert.equal(f.controller.state.messages[1].role,'assistant');assert.equal(f.controller.state.error,'');assert.equal(f.controller.state.draft,'');
});
test('absolute expiration during a visit blocks send without new session or replay',async()=>{
  let time=Date.parse('2026-10-30');let stored={token,expires_at:'2026-10-31T00:00:00Z'};let sends=0;let creates=0;
  const c=createController({now:()=>time,storage:{read:()=>stored,write:v=>{stored=v;},clear:()=>{stored=null;}},api:{getMessages:async()=>ok({count:0,results:[]}),createSession:async()=>{creates++;return ok(credential);},sendMessage:async()=>{sends++;return ok({});}}});
  await c.init();time=Date.parse('2026-11-01');await c.send('Draft');assert.equal(sends,0);assert.equal(creates,0);assert.equal(stored,null);assert.equal(c.state.draft,'Draft');assert.ok(c.state.ended);
});
test('history pagination uses trusted numbered pages and merges older persisted messages',async()=>{
  const f=fixture(credential);const pages=[];
  f.api.getMessages=async(t,p)=>{pages.push(p);return ok({count:101,results:p===2?[msg(101,'assistant')]:Array.from({length:100},(_,i)=>msg(i+1)),next:'https://evil.example'});};
  await f.controller.init();assert.deepEqual(pages,[1,2]);assert.equal(f.controller.state.olderPage,1);assert.deepEqual(f.controller.state.messages.map(m=>m.id),[101]);
  await f.controller.refresh(true);assert.deepEqual(pages,[1,2,1]);assert.equal(f.controller.state.messages.length,101);assert.equal(f.controller.state.olderPage,0);
});
