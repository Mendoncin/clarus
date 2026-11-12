import { u } from './public-id-fixtures.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { createApi, validCredential, parseRetryAfter } from '../../apps/widget/static/widget/js/api.js';
const publicId='12345678-1234-1234-1234-123456789abc';
const token='a'.repeat(43);
const credential={token, expires_at:'2099-01-01T00:00:00Z'};
const message=(id,role)=>({ id: u(id), role,content:'text',created_at:'2026-01-01T00:00:00Z',sources:[]});
const reply=(data,status=200,retry=null)=>({ok:status<400,status,json:async()=>data,headers:{get:()=>retry}});
test('client creates session publicly and uses Widget header with credentials omitted', async()=>{
  const calls=[];
  const responses=[credential,{count:1,results:[message(1,'user')],next:'https://evil.example'}, {status:'insufficient_context',user_message:message(1,'user'),assistant_message:message(2,'assistant')}];
  const api=createApi({publicId,fetchImpl:async(url,options)=>{calls.push({url,options});return reply(responses.shift());}});
  assert.ok((await api.createSession()).ok); assert.ok((await api.getMessages(token,1)).ok); assert.ok((await api.sendMessage(token,' Q ')).ok);
  assert.deepEqual(calls.map(c=>c.url),[`/api/widget/${publicId}/sessions/`,`/api/widget/${publicId}/messages/?page=1&page_size=100`,`/api/widget/${publicId}/messages/`]);
  assert.equal(calls[0].options.headers.Authorization,undefined);
  for(const call of calls){assert.equal(call.options.credentials,'omit');assert.equal(call.options.redirect,'error');assert.equal(call.options.headers['X-CSRFToken'],undefined);}
  assert.equal(calls[1].options.headers.Authorization,`Widget ${token}`);
  assert.deepEqual(JSON.parse(calls[2].options.body),{content:' Q '});
});
test('validates UUID, token, expiration and constructs pagination locally',async()=>{
  assert.throws(()=>createApi({publicId:'../evil'}));
  assert.ok(validCredential(credential));assert.ok(!validCredential({...credential,expires_at:'2000-01-01'}));
  let seen;
  const api=createApi({publicId,fetchImpl:async(url)=>{seen=url;return reply({count:0,results:[],next:'https://evil.example'});}});
  assert.equal((await api.getMessages('invalid')).kind,'authentication');
  await api.getMessages(token,'https://evil.example');assert.equal(seen,`/api/widget/${publicId}/messages/?page=1&page_size=100`);
});
for(const [status,kind] of [[400,'validation'],[401,'authentication'],[404,'unavailable'],[429,'throttled'],[500,'technical'],[502,'technical'],[503,'technical']]) test(`Widget maps ${status} safely with no retry`,async()=>{
  let count=0;const api=createApi({publicId,fetchImpl:async()=>{count++;return reply({detail:'secret'},status,'12');}});
  const result=await api.sendMessage(token,'Q');assert.equal(result.kind,kind);assert.equal(result.retryAfter,12);assert.equal(count,1);assert.ok(!JSON.stringify(result).includes('secret'));
});
test('network, timeout and unreadable success are uncertain without retries',async()=>{
  let calls=0;
  let api=createApi({publicId,fetchImpl:async()=>{calls++;throw new Error('secret');}});
  assert.equal((await api.createSession()).kind,'network');assert.equal(calls,1);
  api=createApi({publicId,fetchImpl:async()=>({ok:true,status:201,json:async()=>{throw Error();}})});
  assert.equal((await api.createSession()).kind,'unexpected');
  let timeout;
  api=createApi({publicId,setTimer:(fn)=>{timeout=fn;return 1;},clearTimer:()=>{},fetchImpl:async()=>{timeout();throw Error();}});
  assert.equal((await api.sendMessage(token,'Q')).kind,'timeout');
  assert.equal(parseRetryAfter('5'),5);assert.equal(parseRetryAfter('bad'),null);
});
test('internal source metadata is rejected at the browser boundary',async()=>{
  const item={...message(2,'assistant'),sources:[{document_name:'name',document_id:1}]};
  const api=createApi({publicId,fetchImpl:async()=>reply({count:1,results:[item]})});
  assert.equal((await api.getMessages(token)).kind,'unexpected');
});
