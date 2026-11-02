import test from 'node:test';
import assert from 'node:assert/strict';
import {installActivation} from '../../apps/web/static/web/js/activation.js';
function fixture(fetchImpl) {
  const originals={location:globalThis.location,FormData:globalThis.FormData};
  globalThis.location={pathname:'/acesso/NQ/definir-senha/'};
  globalThis.FormData=class {constructor(form){this.form=form;}};
  let submit;
  const button={setAttribute(){}}, form={elements:{csrfmiddlewaretoken:{value:'csrf'}},querySelector:()=>button,addEventListener:(event,handler)=>{submit=handler;}};
  const errors={textContent:'',children:[],replaceChildren(){this.children=[];},append(node){this.children.push(node);}};
  const status={textContent:''}, doc={getElementById:id=>({'activation-form':form,'activation-errors':errors,'activation-status':status}[id]),createElement:()=>({textContent:''})};
  const navigations=[];installActivation(doc,fetchImpl,path=>navigations.push(path));
  return {errors,status,navigations,submit:()=>submit({preventDefault(){}}),restore(){globalThis.location=originals.location;globalThis.FormData=originals.FormData;}};
}
test('activation keeps strict Origin/CSRF behavior, posts locally and navigates only to fixed login',async()=>{
  let call;
  const f=fixture(async(...args)=>{call=args;return {ok:true,json:async()=>({activated:true,redirect:'https://evil.example'})};});
  try{await f.submit();assert.equal(call[0],'/acesso/NQ/definir-senha/');assert.equal(call[1].mode,'cors');assert.equal(call[1].credentials,'same-origin');assert.equal(call[1].headers['X-CSRFToken'],'csrf');assert.equal(call[1].headers['Content-Type'],undefined);assert.deepEqual(f.navigations,['/login/']);}finally{f.restore();}
});
test('activation validation messages remain text and an existing focused form stays present',async()=>{
  const f=fixture(async()=>({ok:false,status:400,json:async()=>({errors:{new_password1:['<script>literal validation</script>']}})}));
  try{await f.submit();assert.equal(f.errors.children[0].textContent,'<script>literal validation</script>');assert.deepEqual(f.navigations,[]);}finally{f.restore();}
});
test('activation rejects duplicate submit while pending and never repeats an uncertain operation',async()=>{
  let resolve,calls=0;const pending=new Promise(r=>{resolve=r;});
  const f=fixture(async()=>{calls++;return pending;});
  try{const first=f.submit();await f.submit();assert.equal(calls,1);resolve({ok:false,status:502,json:async()=>{throw Error('SMTP traceback');}});await first;assert.equal(calls,1);assert.doesNotMatch(f.errors.textContent,/SMTP|traceback/);assert.match(f.errors.textContent,/não confirmado/);}finally{f.restore();}
});
test('activation network failures do not expose exceptions or retry passwords',async()=>{
  let calls=0;const f=fixture(async()=>{calls++;throw Error('SECRET');});
  try{await f.submit();assert.equal(calls,1);assert.match(f.errors.textContent,/Nenhuma tentativa automática/);assert.doesNotMatch(f.errors.textContent,/SECRET/);}finally{f.restore();}
});
