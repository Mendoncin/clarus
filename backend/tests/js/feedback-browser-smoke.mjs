// Real Chrome + real Django/PostgreSQL; uses widget_browser_server.py and native CDP.
// No npm packages. Optional CLARUS_BROWSER_RENDERER_REF serves reviewed renderers
// through CDP interception to prove that the original focus defect is detected.
import assert from 'node:assert/strict';
import { spawn, execFileSync } from 'node:child_process';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const base = 'http://localhost:8000';
const executable = process.env.CLARUS_BROWSER || (process.platform === 'win32' ? 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe' : 'chromium');
const overrides = new Map();
if (process.env.CLARUS_BROWSER_RENDERER_REF) {
  for (const app of ['web', 'widget']) {
    const path = `backend/apps/${app}/static/${app}/js/render.js`;
    overrides.set(`/static/${app}/js/render.js`, execFileSync('git', ['show', `${process.env.CLARUS_BROWSER_RENDERER_REF}:${path}`]).toString('base64'));
  }
}
const profile = await mkdtemp(join(tmpdir(), 'clarus-feedback-smoke-'));
const browser = spawn(executable, ['--headless=new', '--no-first-run', '--no-default-browser-check', '--disable-background-networking', '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank'], { stdio: 'ignore' });
let browserError;
browser.on('error', error => { browserError = error; });
const sockets = [];
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
async function until(check, label, timeout = 15000) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    if (browserError) throw browserError;
    if (await check()) return;
    await pause(50);
  }
  throw Error(`Timed out: ${label}`);
}
let passed = 0, failed = 0;
async function check(label, operation) {
  try { assert.equal(await operation(), true); passed++; console.log(`PASS ${label}`); }
  catch (error) { failed++; console.error(`FAIL ${label}: ${error.message}`); }
}
async function target(debug, url) {
  const data = await fetch(`${debug}/json/new?about:blank`, { method: 'PUT' }).then(r => r.json());
  const socket = new WebSocket(data.webSocketDebuggerUrl); sockets.push(socket);
  await new Promise((resolve, reject) => { socket.addEventListener('open', resolve, { once: true }); socket.addEventListener('error', reject, { once: true }); });
  let seq = 0; const pending = new Map(), contexts = new Map(), logs = [];
  const call = (method, params = {}) => new Promise((resolve, reject) => { const id = ++seq; pending.set(id, { resolve, reject }); socket.send(JSON.stringify({ id, method, params })); });
  socket.addEventListener('message', event => {
    const data = JSON.parse(event.data);
    if (data.id) { const p = pending.get(data.id); pending.delete(data.id); if (data.error) p?.reject(Error(data.error.message)); else p?.resolve(data.result); }
    if (data.method === 'Runtime.executionContextsCleared') contexts.clear();
    if (data.method === 'Runtime.executionContextDestroyed') contexts.delete(data.params.executionContextId);
    if (data.method === 'Runtime.executionContextCreated') contexts.set(data.params.context.id, data.params.context);
    if (data.method === 'Log.entryAdded') logs.push(data.params.entry.text);
    if (data.method === 'Fetch.requestPaused') {
      const body = overrides.get(new URL(data.params.request.url).pathname);
      void call('Fetch.fulfillRequest', { requestId: data.params.requestId, responseCode: 200, responseHeaders: [{ name: 'Content-Type', value: 'text/javascript; charset=utf-8' }], body }).catch(error => { browserError = error; });
    }
  });
  const evaluate = async (expression, contextId) => {
    const result = await call('Runtime.evaluate', { expression, ...(contextId ? { contextId } : {}), returnByValue: true, awaitPromise: true });
    if (result.exceptionDetails) throw Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text);
    return result.result.value;
  };
  const child = async expression => {
    const context = [...contexts.values()].find(c => c.origin === base && c.auxData?.isDefault);
    if (!context) return null;
    try { return await evaluate(expression, context.id); }
    catch (error) {
      if (/Cannot find context|Execution context was destroyed|Inspected target navigated/.test(error.message)) return null;
      throw error;
    }
  };
  await call('Page.enable'); await call('Runtime.enable'); await call('Log.enable');
  if (overrides.size) await call('Fetch.enable', { patterns: [...overrides.keys()].map(path => ({ urlPattern: `*${path}` })) });
  await call('Page.addScriptToEvaluateOnNewDocument', { source: `
    window.__nativeFetch=window.fetch; window.__feedbackHold=false; window.__feedbackError=false; window.__feedbackPuts=0;
    window.fetch=async(url,options)=>{
      const feedback=String(url).endsWith('/feedback/') && options?.method==='PUT';
      if(feedback) window.__feedbackPuts++;
      const response=await window.__nativeFetch(url,options);
      if(feedback && window.__feedbackHold) await new Promise(resolve=>{window.__feedbackRelease=()=>{window.__feedbackRelease=null;resolve();};});
      if(feedback && window.__feedbackError){window.__feedbackError=false;return new Response(JSON.stringify({detail:'Not found.'}),{status:404,headers:{'Content-Type':'application/json'}});}
      return response;
    };
  ` });
  await call('Page.navigate', { url });
  await call('Page.bringToFront');
  return { call, evaluate, child, logs };
}
async function enter(page) {
  await page.call('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13, nativeVirtualKeyCode: 13, text: '\r', unmodifiedText: '\r' });
  await page.call('Input.dispatchKeyEvent', { type: 'keyUp', key: 'Enter', code: 'Enter', windowsVirtualKeyCode: 13, nativeVirtualKeyCode: 13 });
}
// Trusted CDP input with coordinate and hit-target proof; no synthetic click.
async function clickChild(page, selector) {
  await page.call('Page.bringToFront');
  const target = await page.child(`(() => {
    const element=document.querySelector(${JSON.stringify(selector)});
    if(!element) throw Error('CDP target missing');
    element.scrollIntoView({block:'nearest',inline:'nearest'});
    const r=element.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2;
    if(r.width<=0 || r.height<=0 || !element.contains(document.elementFromPoint(x,y))) throw Error('CDP child target obscured');
    window.__cdpClickProof=null;
    element.addEventListener('click', event => {window.__cdpClickProof={trusted:event.isTrusted,target:element.contains(event.target),hasFocus:document.hasFocus()};}, {once:true});
    return {x,y,width:innerWidth,height:innerHeight};
  })()`);
  assert.ok(target, 'CDP child context unavailable');
  const offset = await page.evaluate(`(() => {
    const frame=document.querySelector('iframe');
    if(!frame) return {x:0,y:0,scaleX:1,scaleY:1,frame:false};
    const r=frame.getBoundingClientRect(),sx=r.width/frame.offsetWidth,sy=r.height/frame.offsetHeight;
    const x=r.left+(frame.clientLeft+${target.x})*sx,y=r.top+(frame.clientTop+${target.y})*sy;
    if(document.elementFromPoint(x,y)!==frame) throw Error('CDP host iframe target obscured');
    if(frame.clientWidth!==${target.width} || frame.clientHeight!==${target.height}) throw Error('CDP iframe viewport mismatch');
    return {x:r.left+frame.clientLeft*sx,y:r.top+frame.clientTop*sy,scaleX:sx,scaleY:sy,frame:true};
  })()`);
  const x=offset.x+target.x*offset.scaleX,y=offset.y+target.y*offset.scaleY;
  assert.ok(Number.isFinite(x) && Number.isFinite(y), 'CDP coordinates invalid');
  await page.call('Input.dispatchMouseEvent',{type:'mouseMoved',x,y});
  await page.call('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',buttons:1,clickCount:1});
  await page.call('Input.dispatchMouseEvent',{type:'mouseReleased',x,y,button:'left',buttons:0,clickCount:1});
  const proof=await page.child('window.__cdpClickProof');
  assert.equal(proof?.trusted,true,'CDP click must be trusted');
  assert.equal(proof?.target,true,'CDP click must reach requested target');
  assert.equal(proof?.hasFocus,true,'CDP click must activate child document');
  console.log('CDP_ACTIVATION '+JSON.stringify({selector,iframe:offset.frame,topLevelCoordinates:{x,y},...proof}));
}
async function ensureFocus(page) {
  await page.call('Page.bringToFront');
  if(!(await page.child('document.hasFocus()'))) await clickChild(page,'#question');
  assert.equal(await page.child('document.hasFocus()'),true,'Feedback document focus unavailable after real CDP activation');
}
async function focusAction(page, action) {
  await ensureFocus(page);
  await page.child(`document.querySelector('.feedback button[data-feedback-action="${action}"]').focus(); true`);
  const actual = await page.child(`({tag:document.activeElement?.tagName,action:document.activeElement?.dataset.feedbackAction,hasFocus:document.hasFocus(),disabled:document.querySelector('.feedback button[data-feedback-action="${action}"]').disabled})`);
  assert.equal(actual?.action, action, `initial keyboard focus: ${JSON.stringify(actual)}`);
}
const focusedAction = action => `document.activeElement?.dataset.feedbackAction===${JSON.stringify(action)} && document.activeElement.dataset.messageId===window.__feedbackMessageId`;
const settled = `(() => {const b=document.querySelector('.feedback button');return b && !b.disabled && b.getAttribute('aria-disabled')!=='true';})()`;
async function release(page) {
  await page.child('window.__feedbackHold=false; window.__feedbackRelease(); true');
  await until(() => page.child(settled), 'Feedback settled');
}
async function exercise(page, channel, fixture) {
  await page.child(`window.__feedbackMessageId=document.querySelector('.feedback button').dataset.messageId;
    window.__feedbackRegion=document.getElementById('feedback-status');window.__feedbackAnnouncements=[];
    new MutationObserver(()=>window.__feedbackAnnouncements.push(window.__feedbackRegion.textContent)).observe(window.__feedbackRegion,{childList:true,characterData:true,subtree:true});true`);
  for (const action of ['positive', 'negative']) {
    await page.child('window.__feedbackHold=true; true');
    await focusAction(page, action); await enter(page);
    await until(() => page.child('Boolean(window.__feedbackRelease)'), `${channel} ${action} response held`);
    await check(`${channel}: ${action} Enter keeps focus while saving`, () => page.child(focusedAction(action)));
    await check(`${channel}: persistent saving announcement`, () => page.child(`document.getElementById('feedback-status')===window.__feedbackRegion && window.__feedbackRegion.textContent==='Salvando avaliação…'`));
    const puts = await page.child('window.__feedbackPuts'); await enter(page);
    await check(`${channel}: busy keyboard activation does not duplicate PUT`, async () => (await page.child('window.__feedbackPuts')) === puts);
    await release(page);
    await check(`${channel}: ${action} Enter keeps focus after success`, () => page.child(focusedAction(action)));
    await check(`${channel}: ${action} server-confirmed selection`, () => page.child(`document.querySelector('.feedback button[data-feedback-action="${action}"]').getAttribute('aria-pressed')==='true'`));
    await check(`${channel}: persistent success announcement`, () => page.child(`document.getElementById('feedback-status')===window.__feedbackRegion && window.__feedbackRegion.textContent==='Avaliação salva.'`));
  }
  await focusAction(page, 'comment'); await enter(page);
  await until(() => page.child(`Boolean(document.querySelector('.feedback textarea'))`), `${channel} editor open`);
  await check(`${channel}: Comentar Enter keeps focus within same Message`, () => page.child(`(${focusedAction('comment')}) || document.activeElement?.dataset.feedbackDraft===window.__feedbackMessageId`));
  const comment = '<script>literal</script> comentário de teclado';
  await page.child(`const input=document.querySelector('.feedback textarea');input.focus();input.select();true`);
  await page.call('Input.insertText', { text: comment });
  await page.child(`window.__oldTextarea=document.querySelector('.feedback textarea');window.__oldTextarea.setSelectionRange(3,9,'backward');window.__announcementCount=window.__feedbackAnnouncements.length;true`);
  if (channel === 'chat') {
    await page.child(`document.getElementById('retry-navigation').click(); true`);
  } else {
    await page.child(`(async()=>{const config=JSON.parse(document.getElementById('widget-config').textContent);const credential=JSON.parse(localStorage.getItem('clarus-widget:'+config.public_id));
      await fetch('/api/widget/'+config.public_id+'/messages/',{method:'POST',credentials:'omit',headers:{Authorization:'Widget '+credential.token,'Content-Type':'application/json'},body:JSON.stringify({content:'Outro turno para provocar renderização'})});document.getElementById('refresh').click();return true;})()`);
  }
  await until(() => page.child('!window.__oldTextarea.isConnected'), `${channel} unrelated Message rerender`);
  await check(`${channel}: unrelated rerender preserves draft and selection`, () => page.child(`(()=>{const a=document.activeElement;return a?.dataset.feedbackDraft===window.__feedbackMessageId && a.value===${JSON.stringify(comment)} && a.selectionStart===3 && a.selectionEnd===9 && a.selectionDirection==='backward';})()`));
  await check(`${channel}: unrelated render does not repeat announcements`, () => page.child(`window.__feedbackAnnouncements.length===window.__announcementCount && document.getElementById('feedback-status')===window.__feedbackRegion`));
  await page.child('window.__feedbackHold=true; true'); await focusAction(page, 'save'); await enter(page);
  await until(() => page.child('Boolean(window.__feedbackRelease)'), `${channel} comment save held`);
  await check(`${channel}: Salvar Enter keeps focus during save`, () => page.child(focusedAction('save')));
  await release(page);
  await check(`${channel}: Salvar Enter keeps focus after save`, () => page.child(focusedAction('save')));
  await check(`${channel}: comment remains literal text`, () => page.child(`document.querySelector('.feedback textarea').value===${JSON.stringify(comment)} && document.querySelectorAll('.feedback script').length===0`));
  await page.child(`document.querySelector('.feedback textarea').focus(); document.querySelector('.feedback button[data-feedback-action="comment"]').click();true`);
  await check(`${channel}: closing editor falls back within same Message`, () => page.child(focusedAction('comment')));
  await page.child('window.__feedbackError=true; true'); await focusAction(page, 'positive'); await enter(page);
  await until(() => page.child(`Array.from(document.querySelectorAll('.feedback p')).some(p=>p.textContent.includes('Não foi possível'))`), `${channel} local error`);
  await check(`${channel}: error preserves Feedback button focus`, () => page.child(focusedAction('positive')));
  await check(`${channel}: error announced through persistent region`, () => page.child(`document.getElementById('feedback-status')===window.__feedbackRegion && window.__feedbackRegion.textContent.includes('Não foi possível salvar') && !document.querySelector('.feedback [role="status"]')`));
  await check(`${channel}: local 404 preserves chat and sources`, () => page.child(`!document.getElementById('question').disabled && document.querySelectorAll('.feedback').length>0 && Boolean(document.querySelector('.${channel === 'chat' ? 'sources' : 'message.assistant'} li'))`));
  await page.child('window.__feedbackHold=true; true'); await focusAction(page, 'negative'); await enter(page);
  await until(() => page.child('Boolean(window.__feedbackRelease)'), 'manual focus move while pending');
  await page.child(`document.getElementById('question').focus(); true`); await release(page);
  await check(`${channel}: async completion respects manually moved focus`, () => page.child(`document.activeElement===document.getElementById('question')`));
  // Verify authoritative history using real page reload and the same credentials.
  await page.call('Page.reload', { ignoreCache: true });
  await until(() => page.child(`Boolean(document.querySelector('.feedback button[aria-pressed="true"]'))`), `${channel} feedback restored`);
  if (channel === 'widget') await clickChild(page, '#launcher');
  await focusAction(page, 'comment'); await enter(page);
  await check(`${channel}: reload restores persisted comment`, () => page.child(`document.querySelector('.feedback textarea')?.value===${JSON.stringify(comment)}`));
  // Start a response that commits on the server, then leave its view before delivery.
  await page.child('window.__feedbackHold=true; true'); await focusAction(page, 'positive'); await enter(page);
  await until(() => page.child('Boolean(window.__feedbackRelease)'), `${channel} stale response held`);
  if (channel === 'chat') {
    await page.child(`document.querySelector('button[data-conversation-id="${fixture.chat[1].conversation}"]').focus();true`); await enter(page);
    await until(() => page.child(`document.querySelector('.feedback button')?.dataset.messageId==='${fixture.chat[1].message}' && !document.getElementById('question').disabled`), 'second Conversation loaded');
  } else {
    await page.child(`document.getElementById('new').focus();true`); await enter(page);
    await until(() => page.child(`!document.querySelector('.feedback')`), 'new Widget conversation');
  }
  await page.child(`document.getElementById('question').focus();window.__staleRelease=window.__feedbackRelease;window.__feedbackHold=false;window.__staleRelease();true`);
  await pause(250);
  await check(`${channel}: stale completion cannot steal focus`, () => page.child(`document.activeElement===document.getElementById('question')`));
  await check(`${channel}: stale success is not announced in another view`, () => page.child(`document.getElementById('feedback-status').textContent===''`));
  // Preserve the original policy check and its count, proving both policy
  // families independently instead of discarding Permissions Policy messages.
  await check(`${channel}: CSP remains intact`, async () => {
    const permissions=page.logs.filter(log=>/permissions?[- ]policy|focus-without-user-activation/i.test(log));
    const csp=page.logs.filter(log=>/content[- ]security[- ]policy|\bcsp\b|(?:script|frame|connect|style|img)-src|frame-ancestors/i.test(log));
    assert.equal(csp.length,0,`${channel}: CSP violations: ${JSON.stringify(csp)}`);
    assert.equal(permissions.length,0,`${channel}: Permissions Policy violations: ${JSON.stringify(permissions)}`);
    const unclassified=page.logs.filter(log=>/violat|refused/i.test(log) && !permissions.includes(log) && !csp.includes(log));
    assert.equal(unclassified.length,0,`${channel}: unclassified policy errors: ${JSON.stringify(unclassified)}`);
    return true;
  });
}
try {
  const fixture = await fetch(`${base}/__smoke__/feedback-fixture/`).then(r => r.json());
  const portFile = join(profile, 'DevToolsActivePort'); let port;
  await until(async () => { try { port = (await readFile(portFile, 'utf8')).split('\n')[0]; return port; } catch { return false; } }, 'Chrome startup');
  const debug = `http://127.0.0.1:${port}`;
  const chat = await target(debug, `${base}/login/`);
  await until(() => chat.child(`Boolean(document.querySelector('input[name="username"]'))`), 'login page');
  await chat.child(`document.querySelector('input[name="username"]').value=${JSON.stringify(fixture.email)};document.querySelector('input[name="password"]').value=${JSON.stringify(fixture.password)};document.querySelector('form').requestSubmit();true`);
  await until(() => chat.child(`Boolean(document.getElementById('question'))`), 'authenticated Chat');
  await chat.call('Page.navigate', { url: `${base}/chat/?conversation=123` });
  await until(() => chat.child(`document.getElementById('chat-error')?.textContent.includes('Conversa indisponível')`), 'F06 old integer link unavailable');
  await check('F06 A04: old integer link has no private history or integer resolver', () => chat.child(`!document.querySelector('.message') && !location.search.includes('123')`));
  await chat.call('Page.navigate', { url: `${base}/chat/?conversation=${fixture.chat[0].conversation}` });
  await until(() => chat.child(`Boolean(document.querySelector('.feedback'))`), 'persisted Chat response');
  await check('F06 A07: Chat DOM and URL carry public UUIDs', () => chat.child(`/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(new URL(location.href).searchParams.get('conversation')) && Array.from(document.querySelectorAll('.feedback button')).every(b=>/^[0-9a-f-]{36}$/.test(b.dataset.messageId))`));
  const ragBefore = (await fetch(`${base}/__smoke__/stats/`).then(r => r.json())).rag_calls;
  await exercise(chat, 'chat', fixture);
  await check('Chat: Feedback never invokes RAG', async () => (await fetch(`${base}/__smoke__/stats/`).then(r => r.json())).rag_calls === ragBefore);
  const flow = await target(debug, `${base}/chat/`);
  await until(() => flow.child(`Boolean(document.getElementById('question')) && !document.getElementById('question').disabled`), 'F06 Chat draft');
  const sendChat = () => flow.child(`document.getElementById('question').value='Pergunta F06';document.getElementById('question').dispatchEvent(new Event('input'));document.getElementById('composer').requestSubmit();true`);
  await sendChat();
  await until(() => flow.child(`document.querySelectorAll('.message').length===2 && !document.getElementById('question').disabled`), 'F06 Chat first turn');
  await check('F06 A08: Chat creation uses UUID URL', () => flow.child(`/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(new URL(location.href).searchParams.get('conversation'))`));
  await flow.call('Page.reload', { ignoreCache: true });
  await until(() => flow.child(`document.querySelectorAll('.message').length===2 && !document.getElementById('question').disabled`), 'F06 Chat reload history');
  await sendChat();
  await until(() => flow.child(`document.querySelectorAll('.message').length===4 && !document.getElementById('question').disabled`), 'F06 Chat continuation');
  await check('F06 A08: reloaded Chat continues with two USER/ASSISTANT pairs', () => flow.child(`document.querySelectorAll('.message.message-user').length===2 && document.querySelectorAll('.message.message-assistant').length===2`));
  const widget = await target(debug, 'http://localhost:8081');
  await until(() => widget.child(`Boolean(document.getElementById('name')?.textContent)`), 'Widget iframe modules initialized');
  await clickChild(widget, '#launcher');
  await widget.child(`document.getElementById('question').value='Pergunta pública';document.getElementById('question').dispatchEvent(new Event('input'));document.getElementById('composer').requestSubmit();true`);
  await until(() => widget.child(`Boolean(document.querySelector('.feedback'))`), 'persisted Widget response');
  await exercise(widget, 'widget', fixture);
  await check('Widget: controls run inside iframe', () => widget.evaluate(`document.activeElement?.tagName==='IFRAME'`));
} catch (error) {
  failed++; console.error(`FAIL browser scenario: ${error.stack}`);
} finally {
  for (const socket of sockets) socket.close();
  browser.kill();
  await until(() => Promise.resolve(browser.exitCode !== null || browser.signalCode !== null || browserError), 'browser shutdown', 5000).catch(() => {});
  await rm(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
  console.log(`Feedback browser checks: ${passed} passed, ${failed} failed. Real Chrome/Django/PostgreSQL; mocked RAG. No screen reader was tested.`);
  if (failed) process.exitCode = 1;
}
