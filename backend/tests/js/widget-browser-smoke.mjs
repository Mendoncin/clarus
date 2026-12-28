// Optional real-browser integration, no npm dependencies. Start widget_browser_server.py first.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const executable = process.env.CLARUS_BROWSER || (process.platform === 'win32' ? 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe' : 'chromium');
const profile = await mkdtemp(join(tmpdir(), 'clarus-widget-smoke-'));
const browser = spawn(executable, ['--headless=new', '--no-first-run', '--no-default-browser-check', '--disable-background-networking', '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank'], { stdio: 'ignore' });
let browserError;
browser.on('error', error => { browserError = error; });
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
async function until(check, label, timeout = 15000) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    if (browserError) throw browserError;
    const result = await check();
    if (result) return result;
    await pause(100);
  }
  throw new Error(`Timed out: ${label}`);
}
const sockets = [];
async function connect(url) {
  const socket = new WebSocket(url);
  sockets.push(socket);
  await new Promise((resolve, reject) => { socket.addEventListener('open', resolve, { once: true }); socket.addEventListener('error', reject, { once: true }); });
  let seq = 0;
  const pending = new Map(); const contexts = new Map(); const logs = [];
  socket.addEventListener('message', event => {
    const data = JSON.parse(event.data);
    if (data.id) { const operation = pending.get(data.id); pending.delete(data.id); if (data.error) operation?.reject(Error(data.error.message)); else operation?.resolve(data.result); }
    if (data.method === 'Runtime.executionContextsCleared') contexts.clear();
    if (data.method === 'Runtime.executionContextDestroyed') contexts.delete(data.params.executionContextId);
    if (data.method === 'Runtime.executionContextCreated') contexts.set(data.params.context.id, data.params.context);
    if (data.method === 'Log.entryAdded') logs.push(data.params.entry.text);
  });
  const call = (method, params = {}) => new Promise((resolve, reject) => { const id = ++seq; pending.set(id, { resolve, reject }); socket.send(JSON.stringify({ id, method, params })); });
  const evaluate = async (expression, contextId) => {
    const result = await call('Runtime.evaluate', { expression, ...(contextId ? { contextId } : {}), returnByValue: true, awaitPromise: true });
    if (result.exceptionDetails) throw Error('Browser evaluation failed: ' + result.exceptionDetails.text);
    return result.result.value;
  };
  const child = async expression => {
    const context = [...contexts.values()].find(c => c.origin === 'http://localhost:8000' && c.auxData?.isDefault);
    if (!context) return null;
    try { return await evaluate(expression, context.id); } catch { return null; }
  };
  await call('Page.enable'); await call('Runtime.enable'); await call('Log.enable');
  return { call, evaluate, child, contexts, logs };
}
const base = 'http://localhost:8000';
const stats = () => fetch(`${base}/__smoke__/stats/`).then(r => r.json());
async function target(debug, url) {
  const data = await fetch(`${debug}/json/new?${encodeURIComponent(url)}`, { method: 'PUT' }).then(r => r.json());
  return connect(data.webSocketDebuggerUrl);
}
// Compressed text stays in the DOM, so legibility is measured as visible/needed height.
async function layout(page, height) {
  await page.call('Emulation.setDeviceMetricsOverride', { width: 1000, height: height + 24, deviceScaleFactor: 1, mobile: false });
  await until(() => page.child(`innerHeight===${height}`), `panel height ${height}`);
  return page.child(`(() => {
    const box = id => { const e = document.getElementById(id); return { visible: e.clientHeight, needed: e.scrollHeight }; };
    const composer = document.getElementById('composer').getBoundingClientRect();
    return { greeting: box('greeting'), error: box('error'), messages: document.querySelectorAll('.message').length,
      composer: composer.top >= 0 && composer.bottom <= innerHeight };
  })()`);
}
try {
  const initial = await stats(); assert.equal(initial.sessions, 0, 'Start with fresh smoke fixture');
  const activePort = await until(async () => { try { return (await readFile(join(profile, 'DevToolsActivePort'), 'utf8')).split('\n')[0]; } catch { return null; } }, 'browser startup');
  const debug = `http://127.0.0.1:${activePort}`;
  const allowed = await target(debug, 'about:blank');
  // Install before the client captures fetchImpl; controls stay inside the iframe.
  await allowed.call('Page.addScriptToEvaluateOnNewDocument', { source: `
    window.__smokeNativeFetch=window.fetch;
    window.__smokeMode='normal'; window.__smokePosts=0; window.__smokeRelease=null;
    window.fetch=async (url,options)=>{
      const messagePost=String(url).includes('/messages/') && options?.method==='POST';
      const mode=window.__smokeMode;
      if(messagePost) {
        window.__smokePosts++;
        if(mode==='hold') await new Promise(resolve=>{window.__smokeRelease=resolve;});
      }
      const response=await window.__smokeNativeFetch(url,options);
      if(messagePost && mode==='lose') throw new TypeError('Simulated lost response');
      return response;
    };
  ` });
  await allowed.call('Page.navigate', { url: 'http://localhost:8081' });
  await until(() => allowed.child('Boolean(document.getElementById("launcher")) && document.getElementById("greeting")?.textContent.length>0'), 'allowed iframe modules initialized');
  assert.equal(await allowed.evaluate('document.querySelectorAll("iframe").length'), 1, 'duplicate loaders mount once');
  assert.notEqual(await allowed.child('getComputedStyle(document.getElementById("launcher")).display'), 'none');
  assert.equal(await allowed.child('document.getElementById("greeting").textContent'), 'Olá! <script>literal</script>\nSegunda linha da saudação');
  assert.equal((await stats()).sessions, 0);
  await allowed.child('document.getElementById("launcher").click(); true');
  await until(() => allowed.evaluate('parseInt(document.querySelector("iframe").style.width) > 72'), 'open resize message');
  assert.equal((await stats()).sessions, 0, 'opening does not create a session');
  assert.equal(await allowed.evaluate('(() => {try { return document.querySelector("iframe").contentWindow.localStorage.length; } catch { return "cross-origin-blocked"; }})()'), 'cross-origin-blocked');
  const empty = await layout(allowed, 600);
  assert.equal(empty.messages, 0);
  assert.ok(empty.greeting.needed > 50 && empty.greeting.visible === empty.greeting.needed, `two-line greeting without messages: ${JSON.stringify(empty)}`);
  assert.equal(empty.composer, true);
  // Hold only the first message POST to observe its optimistic bubble in the real iframe.
  await allowed.child('window.__smokeMode="hold"; true');
  await allowed.child('document.getElementById("question").value="Pergunta pública";document.getElementById("question").dispatchEvent(new Event("input"));document.getElementById("composer").dispatchEvent(new Event("submit",{cancelable:true}));true');
  await until(() => allowed.child('Boolean(window.__smokeRelease) && document.querySelectorAll(".message.pending").length===1'), 'optimistic USER before response');
  assert.equal(await allowed.child('document.querySelector(".message.pending p").textContent'), 'Pergunta pública');
  assert.match(await allowed.child('document.querySelector(".message.pending strong").textContent'), /envio pendente/);
  assert.equal(await allowed.child('document.getElementById("send").disabled'), true);
  await allowed.child('window.__smokeMode="normal"; window.__smokeRelease(); true');
  await until(() => allowed.child('document.querySelectorAll(".message").length===2 && !document.querySelector(".message.pending")'), 'first anonymous turn reconciled');
  assert.equal(await allowed.child('document.querySelectorAll(".message.user").length'), 1);

  const afterSend = await stats(); assert.equal(afterSend.sessions, 1); assert.equal(afterSend.messages, 2);
  assert.equal(await allowed.child('document.querySelector(".message.assistant li").textContent'), '<img src=x onerror=alert(1)> Manual público');
  assert.equal(await allowed.child('document.querySelectorAll(".message img, #greeting script").length'), 0);
  assert.equal(await allowed.child('getComputedStyle(document.querySelector("header")).color'), 'rgb(0, 0, 0)', 'white primary has black foreground');
  for (const width of [375, 320]) {
    await allowed.call('Emulation.setDeviceMetricsOverride', { width, height: 700, deviceScaleFactor: 1, mobile: true });
    await until(() => allowed.evaluate(`parseInt(document.querySelector('iframe').style.width)===${width - 24}`), `responsive width ${width}`);
    assert.equal(await allowed.child('document.documentElement.scrollWidth<=innerWidth && document.getElementById("composer").getBoundingClientRect().bottom<=innerHeight && document.getElementById("close").getBoundingClientRect().right<=innerWidth'), true, `composer and close visible at ${width}`);
  }
  await allowed.call('Page.reload', { ignoreCache: true });
  await until(() => allowed.child('document.querySelectorAll(".message").length===2'), 'restored history');
  assert.equal((await stats()).sessions, 1);
  // Lose the POST response after persistence; authoritative GET must recover once, without replay.
  await allowed.child(`window.__smokePosts=0; window.__smokeMode='lose';
    document.getElementById('launcher').click();
    document.getElementById('question').value='Entrega incerta';
    document.getElementById('question').dispatchEvent(new Event('input'));
    document.getElementById('composer').dispatchEvent(new Event('submit',{cancelable:true})); true`);
  await until(() => allowed.child('!document.getElementById("send").disabled && document.getElementById("error").textContent.includes("pode ter sido registrada")'), 'uncertain delivery recovery');
  assert.equal(await allowed.child('window.__smokePosts'), 1);
  assert.equal(await allowed.child('document.querySelectorAll(".message.pending").length'), 0);
  assert.equal(await allowed.child('document.querySelectorAll(".message").length'), 4);
  assert.equal(await allowed.child('document.getElementById("question").value'), 'Entrega incerta');
  await allowed.child('window.__smokeMode="normal"; document.getElementById("close").click(); true');
  // Run isolation assertions only within the iframe; no token is returned to host/test output.
  const isolated = await allowed.child(`(async()=>{
    const base='/api/widget/'+JSON.parse(document.getElementById('widget-config').textContent).public_id+'/';
    const created=await fetch(base+'sessions/',{method:'POST',credentials:'omit'}).then(r=>r.json());
    const history=await fetch(base+'messages/',{credentials:'omit',headers:{Authorization:'Widget '+created.token}}).then(r=>r.json());
    const invalid=await fetch(base+'messages/',{method:'POST',credentials:'omit',headers:{Authorization:'Widget '+created.token,'Content-Type':'application/json'},body:JSON.stringify({content:'Q',conversation_id:1})});
    return history.results.length===0 && invalid.status===400;
  })()`);
  assert.equal(isolated, true);
  await fetch(`${base}/__smoke__/clear-throttles/`);
  await allowed.child('document.getElementById("launcher").click();true');
  for (let i = 0; i < 7; i++) {
    await allowed.child(`document.getElementById('question').value='Limite ${i}';document.getElementById('question').dispatchEvent(new Event('input'));document.getElementById('composer').dispatchEvent(new Event('submit',{cancelable:true}));true`);
    await until(() => allowed.child('!document.getElementById("send").disabled'), 'send completed');
  }
  assert.match(await allowed.child('document.getElementById("error").textContent'), /Muitas solicitações.*segundos/);
  // A long conversation must not squeeze the greeting or the error message.
  const full = await layout(allowed, 600);
  assert.ok(full.messages >= 10, 'long conversation');
  for (const id of ['greeting', 'error']) assert.ok(full[id].needed > 0 && full[id].visible === full[id].needed, `${id} legible with messages: ${JSON.stringify(full)}`);
  assert.equal(full.composer, true);
  const short = await layout(allowed, 360);
  assert.equal(short.composer, true, 'composer visible in a short panel');
  for (const id of ['greeting', 'error']) assert.ok(short[id].visible >= short[id].needed / 2, `${id} readable in a short panel: ${JSON.stringify(short)}`);
  await fetch(`${base}/__smoke__/expire/`);
  await allowed.child('document.getElementById("refresh").click();true');
  await until(() => allowed.child('document.getElementById("error").textContent.includes("sessão terminou")'), 'server expiration');
  assert.equal(await allowed.child('localStorage.getItem("clarus-widget:"+JSON.parse(document.getElementById("widget-config").textContent).public_id)===null'), true);
  const disallowed = await target(debug, 'http://127.0.0.1:8082');
  await until(() => disallowed.logs.some(log => log.includes('frame-ancestors')), 'disallowed CSP browser violation');
  assert.equal(await disallowed.child('Boolean(document.getElementById("launcher"))'), null);
  await allowed.child('document.getElementById("new").click();true');
  await fetch(`${base}/__smoke__/unpublish/`);
  await allowed.child('document.getElementById("question").value="Depois";document.getElementById("question").dispatchEvent(new Event("input"));document.getElementById("composer").dispatchEvent(new Event("submit",{cancelable:true}));true');
  await until(() => allowed.child('document.getElementById("error").textContent==="Assistente indisponível."'), 'unpublished safe failure');
  console.log('PASS: actual Chromium embedding, allow/deny CSP, duplicate loader, no eager session, optimistic USER and successful reconciliation, uncertain send without retry, safe text, cross-origin storage, restoration, session isolation, 429, expiry, unpublish, aggressive CSS, 375px/320px layout, legible greeting and error. RAG mocked; no OpenAI calls.');
} finally {
  for (const socket of sockets) socket.close();
  browser.kill();
  await until(() => Promise.resolve(browser.exitCode !== null || browser.signalCode !== null || browserError), 'browser shutdown', 5000).catch(() => {});
  await rm(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 });
}
