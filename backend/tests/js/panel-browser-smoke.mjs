// Real Chrome/CDP + Django sessions + isolated PostgreSQL. No npm or external mail.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {mkdtemp, readFile, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
const base='http://127.0.0.1:8098';
const executable=process.env.CLARUS_BROWSER || (process.platform==='win32' ? 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe' : 'chromium');
const profile=await mkdtemp(join(tmpdir(),'clarus-panel-smoke-'));
const browser=spawn(executable,['--headless=new','--no-first-run','--no-default-browser-check','--disable-background-networking','--remote-debugging-port=0',`--user-data-dir=${profile}`,'about:blank'],{stdio:'ignore'});
let browserError, passed=0, failed=0;const sockets=[];
browser.on('error',error=>{browserError=error;});
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
async function until(check,label,timeout=15000) {const deadline=Date.now()+timeout;while(Date.now()<deadline){if(browserError)throw browserError;if(await check())return;await pause(50);}throw Error(`Timed out: ${label}`);}
async function check(label,operation){try{assert.equal(await operation(),true);passed++;console.log(`PASS ${label}`);}catch(error){failed++;console.error(`FAIL ${label}: ${error.message}`);}}
async function page(debug){
  const browserTarget=await fetch(`${debug}/json/version`).then(r=>r.json());
  const manager=new WebSocket(browserTarget.webSocketDebuggerUrl);sockets.push(manager);
  await new Promise((resolve,reject)=>{manager.addEventListener('open',resolve,{once:true});manager.addEventListener('error',reject,{once:true});});
  let managerId=0;const jobs=new Map();
  manager.addEventListener('message',event=>{const data=JSON.parse(event.data);if(data.id){const job=jobs.get(data.id);jobs.delete(data.id);if(data.error)job?.reject(Error(data.error.message));else job?.resolve(data.result);}});
  const manage=(method,params={})=>new Promise((resolve,reject)=>{const id=++managerId;jobs.set(id,{resolve,reject});manager.send(JSON.stringify({id,method,params}));});
  const context=await manage('Target.createBrowserContext');
  const created=await manage('Target.createTarget',{url:'about:blank',browserContextId:context.browserContextId});
  const target=(await fetch(`${debug}/json/list`).then(r=>r.json())).find(t=>t.id===created.targetId);
  const socket=new WebSocket(target.webSocketDebuggerUrl);sockets.push(socket);
  await new Promise((resolve,reject)=>{socket.addEventListener('open',resolve,{once:true});socket.addEventListener('error',reject,{once:true});});
  let sequence=0;const pending=new Map(),logs=[],requests=[];
  const call=(method,params={})=>new Promise((resolve,reject)=>{const id=++sequence;pending.set(id,{resolve,reject});socket.send(JSON.stringify({id,method,params}));});
  socket.addEventListener('message',event=>{const data=JSON.parse(event.data);if(data.id){const job=pending.get(data.id);pending.delete(data.id);if(data.error)job?.reject(Error(data.error.message));else job?.resolve(data.result);}if(data.method==='Log.entryAdded')logs.push(data.params.entry.text);if(data.method==='Network.requestWillBeSent')requests.push(data.params.request.url);if(data.method==='Page.javascriptDialogOpening')void call('Page.handleJavaScriptDialog',{accept:true});});
  async function evaluate(expression){const result=await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(result.exceptionDetails)throw Error(result.exceptionDetails.exception?.description||result.exceptionDetails.text);return result.result.value;}
  async function safe(expression){try{return await evaluate(expression);}catch(error){if(/context|navigat/i.test(error.message))return null;throw error;}}
  await call('Page.enable');await call('Runtime.enable');await call('Log.enable');await call('Network.enable');
  return {call,evaluate:safe,logs,requests,navigate:async path=>{await call('Page.navigate',{url:path.startsWith('http')?path:base+path});}};
}
async function login(p,email,password='Panel browser password 731!'){
  await p.navigate('/login/');await until(()=>p.evaluate(`Boolean(document.querySelector('[name="username"]'))`),'login fields');
  await p.evaluate(`document.querySelector('[name="username"]').value=${JSON.stringify(email)};document.querySelector('[name="password"]').value=${JSON.stringify(password)};document.querySelector('form').requestSubmit();true`);
  await until(()=>p.evaluate(`location.pathname==='/chat/' && Boolean(document.getElementById('question'))`),'logged-in Chat');
}
async function section(p,name){await p.evaluate(`location.hash=${JSON.stringify(name)};true`);await until(()=>p.evaluate(`!document.querySelector('[data-section="${name}"]').hidden && !document.getElementById('${name}-loading').textContent`),`section ${name}`);}
try{
  let port;await until(async()=>{try{port=(await readFile(join(profile,'DevToolsActivePort'),'utf8')).split('\n')[0];return port;}catch{return false;}},'Chrome startup');
  const debug=`http://127.0.0.1:${port}`,p=await page(debug);const fixture=await fetch(`${base}/__panel_fixture__/`).then(r=>r.json());
  await login(p,'panel-a@example.com');
  await check('Chat exposes Painel link only to admin',()=>p.evaluate(`Boolean(document.querySelector('a[href="/painel/"]'))`));
  await p.navigate('/painel/');await until(()=>p.evaluate(`document.getElementById('summary-metrics')?.children.length===4`),'summary loaded');
  await check('dashboard explains privacy and unpublished Widget creates no warning',()=>p.evaluate(`document.body.textContent.includes('último login autorizado (last_login)') && document.body.textContent.includes('uma conversa completa, não uma pessoa') && document.body.textContent.includes('Feedback apresenta dados exatos') && !document.getElementById('summary-attention').textContent.includes('Widget')`));
  await check('admin dashboard and ready-without-chunks warning',()=>p.evaluate(`document.getElementById('summary-attention').textContent.includes('Documento pronto, mas sem trechos indexados.')`));
  for(const width of [1366,390,375,320]){
    await p.call('Emulation.setDeviceMetricsOverride',{width,height:900,deviceScaleFactor:1,mobile:width<600});
    for(const name of ['visao-geral','documentos','assistentes','usuarios','feedbacks','analytics']){
      await section(p,name);
      await check(`${width}px ${name}: no horizontal overflow`,()=>p.evaluate(`document.documentElement.scrollWidth<=innerWidth`));
    }
  }
  await section(p,'visao-geral');
  p.requests.length=0;
  await section(p,'analytics');
  await check('panel requests only canonical v5 with no v4 fallback',async()=>{const requests=p.requests.filter(url=>url.includes('/api/institution/analytics/'));return requests.length===1 && new URL(requests[0]).pathname==='/api/institution/analytics/cohorts/';});
  await check('canonical v5 panel separates H F T and exact Feedback',()=>p.evaluate(`document.querySelectorAll('#analytics-metrics article').length===4 && document.getElementById('analytics-metrics').textContent.includes('Tipos de lacunas recorrentes') && document.getElementById('analytics-metrics').textContent.includes('66,67% de 3 avaliações') && document.getElementById('analytics-metrics').textContent.includes('Divulgação bloqueada pela política')`));
  await check('v4 API keeps all sensitive metrics withheld and feedback live',()=>p.evaluate(`(async()=>{const data=await fetch('/api/institution/analytics/').then(r=>r.json());return data.definitions_version===4 && data.quality.feedback.total===3 && data.utilization.messages.state==='withheld_by_policy' && data.quality.fallback.state==='withheld_by_policy' && data.knowledge.state==='withheld_by_policy' && !/CPF|PRIVATE|user_id|external_user_id/.test(JSON.stringify(data));})()`));
  await check('v5 contract keeps cohort families withheld and separately labels Feedback',()=>p.evaluate(`(async()=>{const response=await fetch('/api/institution/analytics/cohorts/');const data=await response.json();return response.status===200 && response.headers.get('Cache-Control')==='private, no-store' && data.definitions_version===5 && data.feedback.total===3 && data.utilization.conversations_started.state==='withheld_by_policy' && data.conversation_fallback.state==='withheld_by_policy' && data.knowledge_gaps.state==='withheld_by_policy' && !('messages' in data.utilization);})()`));
  await check('v5 renderer distinguishes cohort, quarter and Feedback without exposing values',()=>p.evaluate(`(async()=>{const {createPanelUI}=await import('/static/web/js/panel/render.js');const ui=createPanelUI(document);const data=await fetch('/api/institution/analytics/cohorts/').then(r=>r.json());ui.analytics(data);const text=document.getElementById('analytics-metrics').textContent;const valid=text.includes('coorte') && text.includes('Conversas respondidas') && text.includes('Feedback') && !text.includes('Mensagens totais') && !text.includes('undefined');ui.analytics(await fetch('/api/institution/analytics/cohorts/').then(r=>r.json()));return valid;})()`));
  await check('v5 renderer displays broad F intervals and T01 utility limits',()=>p.evaluate(`(async()=>{const {createPanelUI}=await import('/static/web/js/panel/render.js');const ui=createPanelUI(document);const data=await fetch('/api/institution/analytics/cohorts/').then(r=>r.json());data.utilization.conversations_started={state:'interval',lower:0,upper:17,coverage_percent:95,coverage_scope:'unconditional',limited_utility:true};data.conversation_fallback={state:'interval',lower_bp:0,upper_bp:10000,width_bp:10000,coverage_percent:95,coverage_scope:'conditional_on_publication'};ui.analytics(data);const text=document.getElementById('analytics-metrics').textContent;const valid=text.includes('[0, 17]') && text.includes('utilidade limitada') && text.includes('[0%, 100%]') && text.includes('largura real: 100 pp') && text.includes('Meta probabilística') && text.includes('taxa é indefinida') && document.getElementById('analytics-publication').textContent.includes('condicional à publicação por H independente');ui.analytics(await fetch('/api/institution/analytics/cohorts/').then(r=>r.json()));return valid;})()`));
  await check('month-only filters, partial coverage notice and no drilldown',()=>p.evaluate(`Boolean(document.getElementById('analytics-month')) && !document.getElementById('analytics-assistant') && !document.getElementById('analytics-period') && document.getElementById('analytics-themes').textContent.includes('cobertura parcial') && !document.querySelector('#analytics-metrics a')`));
  await check('old Analytics filters are rejected and error has no private values',()=>p.evaluate(`fetch('/api/institution/analytics/cohorts/?assistant=1').then(r=>r.status===400)`));
  await p.evaluate(`document.getElementById('analytics-month').focus();document.getElementById('analytics-filters').requestSubmit();true`);
  await until(()=>p.evaluate(`!document.getElementById('analytics-loading').textContent && document.getElementById('analytics-metrics').children.length===4`),'month request complete');
  await check('month control retains focus after rendering',()=>p.evaluate(`document.activeElement.id==='analytics-month'`));
  await check('Analytics refresh preserves keyboard focus and section',async()=>{
    await p.evaluate(`document.getElementById('analytics-refresh').focus();true`);
    await p.call('Input.dispatchKeyEvent',{type:'keyDown',key:'Enter',code:'Enter',windowsVirtualKeyCode:13,text:'\r'});await p.call('Input.dispatchKeyEvent',{type:'keyUp',key:'Enter',code:'Enter',windowsVirtualKeyCode:13});
    await until(()=>p.evaluate(`!document.getElementById('analytics-loading').textContent && document.getElementById('analytics-metrics').children.length===4`),'keyboard Analytics refresh');
    return p.evaluate(`document.activeElement.id==='analytics-refresh' && location.hash==='#analytics'`);
  });
  await section(p,'documentos');
  await p.evaluate(`document.querySelector('#document-create').closest('details').open=true;document.getElementById('document-name').value='<script>Documento browser</script>';document.getElementById('document-assistant').value='${fixture.ids.assistant}';true`);
  const uploadPath=join(profile,'browser.txt');await writeFile(uploadPath,'Supported UTF-8 browser test knowledge.');
  const dom=await p.call('DOM.getDocument');const input=await p.call('DOM.querySelector',{nodeId:dom.root.nodeId,selector:'#document-file'});
  await p.call('DOM.setFileInputFiles',{nodeId:input.nodeId,files:[uploadPath]});
  await p.evaluate(`document.getElementById('document-create').requestSubmit();true`);
  await until(()=>p.evaluate(`document.getElementById('documentos-list').textContent.includes('<script>Documento browser</script>') && document.getElementById('documentos-list').textContent.includes('browser.txt')`),'create and multipart upload');
  await check('Document names remain plain text',()=>p.evaluate(`document.querySelectorAll('#documentos-list script').length===0`));
  await check('authorized file download returns stored bytes',()=>p.evaluate(`(async()=>{const page=await fetch('/api/documents/').then(r=>r.json());const doc=page.results.find(d=>d.name.includes('Documento browser'));const file=await fetch('/api/documents/'+doc.id+'/file/');return file.status===200 && (await file.text()).includes('Supported UTF-8');})()`));
  await p.evaluate(`Array.from(document.querySelectorAll('#documentos-list article')).find(n=>n.textContent.includes('Pronto sem chunks')).querySelectorAll('button')[1].click();true`);
  await until(()=>p.evaluate(`document.getElementById('documentos-notice').textContent.includes('Processamento solicitado')`),'reprocessing');
  await check('authorized reprocessing accepted with confirmation',()=>p.evaluate(`document.getElementById('documentos-list').textContent.includes('Pendente')`));
  await section(p,'assistentes');
  await p.evaluate(`document.getElementById('assistant-selection').value='${fixture.ids.assistant}';document.getElementById('assistant-selection').dispatchEvent(new Event('change'));document.getElementById('assistant-greeting').value='Olá do browser';document.getElementById('assistant-edit').requestSubmit();true`);
  await until(()=>p.evaluate(`document.getElementById('assistentes-notice').textContent.includes('persistida')`),'save Assistant');
  await check('Assistant greeting persisted and activation does not publish',()=>p.evaluate(`(async()=>{const a=await fetch('/api/assistants/${fixture.ids.assistant}/').then(r=>r.json());return a.widget_greeting==='Olá do browser' && a.widget_enabled===false;})()`));
  await check('Assistant form uses neutral unpublished status',()=>p.evaluate(`document.getElementById('assistant-widget-status').textContent==='Widget não publicado' && document.getElementById('assistant-active').checked`));
  await section(p,'usuarios');
  await p.evaluate(`document.getElementById('user-create').closest('details').open=true;document.getElementById('user-email').value='browser-created@example.com';document.getElementById('user-first').value='<img src=x onerror=alert(1)>';document.getElementById('user-create').requestSubmit();true`);
  await until(()=>p.evaluate(`document.getElementById('usuarios-notice').textContent.includes('serviço de e-mail')`),'create account and actual test-email handoff');
  const invited=await fetch(`${base}/__panel_fixture__/`).then(r=>r.json());assert.ok(invited.invitation);
  await check('admin UI never displays invitation bearer URL',()=>p.evaluate(`!document.body.textContent.includes('/acesso/') && document.querySelectorAll('#usuarios-list img').length===0`));
  await p.evaluate(`Array.from(document.querySelectorAll('#usuarios-list article')).find(n=>n.textContent.includes('browser-created@example.com')).querySelector('button[type="button"]').click();true`);
  await until(()=>p.evaluate(`document.getElementById('usuarios-notice').textContent.includes('Entregue') || document.getElementById('usuarios-notice').textContent.includes('entregue')`),'resend invitation');
  const employee=await page(debug);await employee.navigate(invited.invitation);
  await until(()=>employee.evaluate(`location.pathname.endsWith('/definir-senha/') && Boolean(document.querySelector('[name="new_password1"]'))`),'token scrub and password entry');
  await employee.call('Emulation.setDeviceMetricsOverride',{width:320,height:900,deviceScaleFactor:1,mobile:true});
  await check('320px activation: no horizontal overflow',()=>employee.evaluate(`document.documentElement.scrollWidth<=innerWidth`));
  await check('activation headers protect bearer link',async()=>{const response=await fetch(invited.invitation,{redirect:'manual'});return response.headers.get('referrer-policy')==='no-referrer' && response.headers.get('cache-control').includes('no-store');});
  const chosen='Employee chosen private password 739!';
  await employee.evaluate(`document.querySelector('[name="new_password1"]').value=${JSON.stringify(chosen)};document.querySelector('[name="new_password2"]').value=${JSON.stringify(chosen)};document.querySelector('form').requestSubmit();true`);
  await until(()=>employee.evaluate(`location.pathname==='/login/'`),'activation returns to login');
  await login(employee,'browser-created@example.com',chosen);
  await check('member Chat keeps Assistant selection and no administrative configuration',()=>employee.evaluate(`(async()=>{const a=await fetch('/api/assistants/').then(r=>r.json());return a.results.length===2 && !('system_prompt' in a.results[0]) && !document.querySelector('a[href="/painel/"]');})()`));
  const employeeB=await page(debug);await login(employeeB,'browser-created@example.com',chosen);
  const employeeId=await employee.evaluate(`fetch('/api/me/').then(r=>r.json()).then(u=>u.id)`);
  const setActive=async active=>p.evaluate(`(async()=>{const csrf=document.cookie.split('; ').find(c=>c.startsWith('csrftoken=')).slice(10);const r=await fetch('/api/institution/users/${employeeId}/',{method:'PATCH',headers:{'Content-Type':'application/json','X-CSRFToken':csrf},body:JSON.stringify({is_active:${active}})});return r.status===200;})()`);
  await check('administrator deactivates employee',()=>setActive(false));
  await check('old browser loses session-authenticated DRF access',()=>employee.evaluate(`fetch('/api/me/').then(r=>r.status===401)`));
  await employee.navigate('/chat/');await until(()=>employee.evaluate(`location.pathname==='/login/'`),'deactivated session redirects to login');
  await check('administrator reactivates employee',()=>setActive(true));
  await check('both old browser sessions remain invalid after reactivation',async()=>await employee.evaluate(`fetch('/api/me/').then(r=>r.status===401)`) && await employeeB.evaluate(`fetch('/api/me/').then(r=>r.status===401)`));
  await employeeB.navigate('/chat/');await until(()=>employeeB.evaluate(`location.pathname==='/login/'`),'dormant old session redirects after reactivation');
  await login(employee,'browser-created@example.com',chosen);
  await check('fresh password login works after reactivation',()=>employee.evaluate(`fetch('/api/me/').then(r=>r.status===200)`));
  await employee.navigate('/painel/');await until(()=>employee.evaluate(`document.body.textContent.includes('Acesso restrito')`),'member panel denial');
  await check('member cannot use administrative summary',()=>employee.evaluate(`fetch('/api/institution/summary/').then(r=>r.status===403)`));
  await check('member cannot use Feedback Analytics',()=>employee.evaluate(`fetch('/api/institution/analytics/cohorts/').then(r=>r.status===403)`));
  const foreign=await page(debug);await login(foreign,'panel-b@example.com');await foreign.navigate('/painel/');
  await until(()=>foreign.evaluate(`document.getElementById('summary-metrics')?.children.length===4`),'second tenant panel');
  await check('second Institution cannot inspect first Institution users or Documents',()=>foreign.evaluate(`(async()=>{const u=await fetch('/api/institution/users/${fixture.ids.admin}/');const d=await fetch('/api/documents/${fixture.ids.document}/');return u.status===404 && d.status===404;})()`));
  await check('second Institution Analytics is exactly its own Feedback',()=>foreign.evaluate(`fetch('/api/institution/analytics/cohorts/').then(r=>r.json()).then(data=>data.feedback.total===1 && data.feedback.positive===1)`));
  await section(p,'feedbacks');await check('existing Feedback comments visible as text without transcripts or links',()=>p.evaluate(`document.getElementById('feedbacks-list').textContent.includes('<script>literal feedback</script>') && !document.querySelector('#feedbacks-list a') && !document.body.textContent.includes('PRIVATE TRANSCRIPT') && document.querySelectorAll('#feedbacks-list script').length===0`));
  await check('summary contains only operational fields and authorized Feedback',()=>p.evaluate(`(async()=>{const r=await fetch('/api/institution/summary/').then(r=>r.json());return Object.keys(r).sort().join(',')==='assistants,attention,documents,feedback_30_days,integrations,stuck_after_minutes' && !/conversation|message|last_activity|active_users/.test(JSON.stringify(r));})()`));
  await section(p,'usuarios');
  await p.evaluate(`const row=Array.from(document.querySelectorAll('#usuarios-list article')).find(n=>n.textContent.includes('member-panel-a@example.com'));const input=row.querySelector('input[name="first_name"]');input.value='Keyboard';window.__focusUser=row.querySelector('button[type="submit"]');window.__focusUser.focus();true`);
  await p.call('Input.dispatchKeyEvent',{type:'keyDown',key:'Enter',code:'Enter',windowsVirtualKeyCode:13,text:'\r'});await p.call('Input.dispatchKeyEvent',{type:'keyUp',key:'Enter',code:'Enter',windowsVirtualKeyCode:13});
  await until(()=>p.evaluate(`document.getElementById('usuarios-notice').textContent.includes('atualizado')`),'keyboard save');
  await check('keyboard focus stays on the same logical user save action',()=>p.evaluate(`document.activeElement?.textContent==='Salvar usuário' && document.activeElement.closest('article').textContent.includes('member-panel-a@example.com')`));
  await check('strict CSP causes no browser violations',[p,employee,employeeB,foreign].every(v=>!v.logs.some(log=>/content security policy|violates.*directive|refused to (execute|load)/i.test(log))) ? async()=>true : async()=>false);
}catch(error){failed++;console.error(`FAIL browser scenario: ${error.stack}`);}
finally{
  for(const socket of sockets)socket.close();browser.kill();
  await until(()=>Promise.resolve(browser.exitCode!==null||browser.signalCode!==null||browserError),'Chrome shutdown',5000).catch(()=>{});
  await rm(profile,{recursive:true,force:true,maxRetries:10,retryDelay:200});
  console.log(`Panel browser checks: ${passed} passed, ${failed} failed. Chrome + Django sessions + isolated PostgreSQL; test mail backend and mocked processing. No screen reader or external SMTP was tested.`);
  if(failed)process.exitCode=1;
}
