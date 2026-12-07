// P3 extends the repository's native CDP pattern; no npm automation dependency.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtemp, readFile, writeFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, dirname, basename, resolve } from 'node:path';

const config = JSON.parse(await readFile(process.argv[2], 'utf8'));
const origins = new Set([config.base, config.allowed, config.scriptDenied, config.ancestorDenied]);
for (const origin of origins) {
  const url = new URL(origin);
  assert.equal(url.protocol, 'http:');
  assert.ok(['localhost', '127.0.0.1'].includes(url.hostname));
}
assert.equal(new URL(config.base).hostname, 'localhost');
assert.equal(new URL(config.allowed).hostname, '127.0.0.1');
const executable = process.env.CLARUS_BROWSER || (process.platform === 'win32' ? 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe' : 'chromium');
const profile = await mkdtemp(join(tmpdir(), 'clarus-bk023-chrome-'));
const browser = spawn(executable, ['--headless=new', '--enable-automation', '--disable-extensions', '--disable-breakpad', '--disable-crash-reporter', '--no-first-run', '--no-default-browser-check', '--disable-background-networking', '--disable-component-update', '--disable-sync', '--no-proxy-server', '--remote-debugging-port=0', `--user-data-dir=${profile}`, '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1', 'about:blank'], { stdio: 'ignore' });
let browserError, activePort, debug, control;
browser.on('error', error => { browserError = error; });
const sockets = [];
const evidence = { scenario: config.mode, successfulTurns: 0, requests: [], cleanup: false };
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
async function until(check, label, timeout = 15000) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    if (browserError) throw browserError;
    const value = await check();
    if (value) return value;
    await pause(40);
  }
  const error = Error(`P3_DEADLINE ${label}`);
  error.observedCheck = label;
  throw error;
}
async function localFetch(url, options) {
  assert.ok(origins.has(new URL(url).origin) || new URL(url).origin === debug, 'P3_NODE_NONLOOPBACK');
  try { return await fetch(url, { ...options, signal: AbortSignal.timeout(10000) }); }
  catch (error) { throw Error(`P3_HTTP ${new URL(url).pathname}: ${error.name}`); }
}
async function connect(url) {
  assert.equal(new URL(url).hostname, '127.0.0.1');
  const socket = new WebSocket(url); sockets.push(socket);
  await new Promise((resolve, reject) => { socket.addEventListener('open', resolve, { once: true }); socket.addEventListener('error', reject, { once: true }); });
  let seq = 0;
  const pending = new Map(), contexts = new Map(), sessions = new Set(['']);
  const logs = [], failures = [], responses = [], requests = [], setup = [], guardErrors = [], sites = [];
  const call = (method, params = {}, sessionId = '') => new Promise((resolve, reject) => {
    const id = ++seq;
    const timer = setTimeout(() => { pending.delete(id); reject(Error(`CDP deadline ${method}`)); }, 15000);
    pending.set(id, { resolve, reject, timer });
    socket.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
  });
  async function enable(sessionId = '') {
    sessions.add(sessionId);
    for (const method of ['Page.enable', 'Runtime.enable', 'Log.enable', 'Network.enable']) await call(method, {}, sessionId);
    await call('Fetch.enable', { patterns: [{ urlPattern: '*', requestStage: 'Request' }] }, sessionId);
    await call('Target.setAutoAttach', { autoAttach: true, waitForDebuggerOnStart: false, flatten: true }, sessionId);
  }
  socket.addEventListener('message', event => {
    const data = JSON.parse(event.data), sid = data.sessionId || '', p = data.params;
    if (data.id) {
      const job = pending.get(data.id); pending.delete(data.id);
      if (job) { clearTimeout(job.timer); if (data.error) job.reject(Error(data.error.message)); else job.resolve(data.result); }
      return;
    }
    if (data.method === 'Target.attachedToTarget') setup.push(enable(p.sessionId).catch(error => guardErrors.push(error.message)));
    if (data.method === 'Target.detachedFromTarget') { sessions.delete(p.sessionId); for (const [key, c] of contexts) if (c.sessionId === p.sessionId) contexts.delete(key); }
    if (data.method === 'Runtime.executionContextsCleared') for (const [key, c] of contexts) { if (c.sessionId === sid) contexts.delete(key); }
    if (data.method === 'Runtime.executionContextDestroyed') contexts.delete(`${sid}:${p.executionContextId}`);
    if (data.method === 'Runtime.executionContextCreated') contexts.set(`${sid}:${p.context.id}`, { ...p.context, sessionId: sid });
    if (data.method === 'Log.entryAdded') logs.push(p.entry.text);
    if (data.method === 'Network.requestWillBeSent') requests.push({ sessionId: sid, id: p.requestId, url: p.request.url, method: p.request.method });
    if (data.method === 'Network.requestWillBeSentExtraInfo') sites.push({ sessionId: sid, id: p.requestId, site: Object.entries(p.headers).find(([k]) => k.toLowerCase() === 'sec-fetch-site')?.[1] });
    if (data.method === 'Network.loadingFailed') failures.push({ sessionId: sid, id: p.requestId, error: p.errorText, blockedReason: p.blockedReason });
    if (data.method === 'Network.responseReceived') responses.push({ sessionId: sid, id: p.requestId, url: p.response.url, status: p.response.status, headers: p.response.headers });
    if (data.method === 'Fetch.requestPaused') {
      const permitted = origins.has(new URL(p.request.url).origin);
      if (!permitted) guardErrors.push('P3_BROWSER_NONLOOPBACK');
      call(permitted ? 'Fetch.continueRequest' : 'Fetch.failRequest', { requestId: p.requestId, ...(!permitted ? { errorReason: 'BlockedByClient' } : {}) }, sid).catch(error => guardErrors.push(error.message));
    }
  });
  async function evaluate(expression, context) {
    const result = await call('Runtime.evaluate', { expression, ...(context ? { contextId: context.id } : {}), returnByValue: true, awaitPromise: true }, context?.sessionId);
    if (result.exceptionDetails) throw Error('P3 browser evaluation: ' + (result.exceptionDetails.exception?.description || result.exceptionDetails.text));
    return result.result.value;
  }
  async function child(expression) {
    const context = [...contexts.values()].find(c => c.origin === config.base && c.auxData?.isDefault);
    if (!context) return null;
    try { return await evaluate(expression, context); }
    catch (error) {
      if (/Cannot find context|context was destroyed|navigated|Session with given id not found/.test(error.message)) return null;
      if (!contexts.has(`${context.sessionId}:${context.id}`)) return null;
      throw error;
    }
  }
  return { call, evaluate, child, enable, sessions, contexts, logs, failures, responses, requests, setup, guardErrors, sites };
}
async function target(url) {
  console.log('CDP creating target');
  const data = await localFetch(`${debug}/json/new?${encodeURIComponent('about:blank')}`, { method: 'PUT' }).then(r => r.json());
  const page = await connect(data.webSocketDebuggerUrl);
  console.log('CDP enabling target');
  await page.enable();
  await page.call('Page.addScriptToEvaluateOnNewDocument', { source: `window.__bk023Messages=[];addEventListener('message',e=>window.__bk023Messages.push(e.data));` });
  await page.call('Page.navigate', { url });
  console.log('CDP target navigation started');
  return page;
}
const stats = () => localFetch(`${config.base}/__bk023__/stats/`).then(r => r.json());
const submit = page => page.child(`document.getElementById('question').value='prazo matricula';document.getElementById('question').dispatchEvent(new Event('input'));document.getElementById('composer').requestSubmit();true`);
async function readTurn(page, expectedCount) {
  await until(() => page.child(`document.querySelectorAll('.message').length===${expectedCount} && !document.getElementById('send').disabled`), 'real turn DOM');
  const dom = await page.child(`(()=>{const a=[...document.querySelectorAll('.message.assistant')].at(-1);return {answer:a.querySelector('p').textContent,sourceNames:[...a.querySelectorAll('li')].map(n=>n.textContent),messageId:a.querySelector('[data-message-id]').dataset.messageId}})()`);
  assert.ok(dom.answer.includes(config.marker), 'P3_DOM_EVIDENCE_MISSING');
  for (const marker of config.forbidden) assert.ok(!dom.answer.includes(marker), 'P3_DOM_FOREIGN_EVIDENCE');
  assert.ok(dom.sourceNames.length > 0, 'P3_DOM_SOURCE_MISSING');
  Object.assign(evidence, dom); evidence.successfulTurns++;
}
async function privacy(page) {
  // Comparisons happen inside the iframe; the credential never leaves it.
  assert.equal(await page.child(`(()=>{const k='clarus-widget:'+${JSON.stringify(config.publicId)};let t;try{t=JSON.parse(localStorage.getItem(k))?.token}catch{};return !t || (!document.documentElement.outerHTML.includes(t)&&!location.href.includes(t))})()`), true, 'P3_TOKEN_IN_DOM');
  assert.equal(await page.evaluate(`(()=>{try{return document.querySelector('iframe').contentWindow.localStorage.length}catch{return 'blocked'}})()`), 'blocked', 'P3_HOST_READS_IFRAME_STORAGE');
  assert.equal(await page.evaluate(`!Object.keys(localStorage).some(k=>k.startsWith('clarus-widget:')) && !/[A-Za-z0-9_-]{43}/.test(document.body.textContent)`), true, 'P3_HOST_CREDENTIAL');
  assert.equal(await page.child(`document.cookie===''`), true, 'P3_UNEXPECTED_COOKIE');
  const hostMessages = await page.evaluate('window.__bk023Messages');
  assert.equal(await page.child(`(()=>{let t;try{t=JSON.parse(localStorage.getItem('clarus-widget:'+${JSON.stringify(config.publicId)}))?.token}catch{};return !t||!JSON.stringify(${JSON.stringify([...page.logs, ...hostMessages])}).includes(t)})()`), true, 'P3_TOKEN_IN_PUBLIC_LOG_OR_MESSAGE');
}
try {
  activePort = await until(async () => { try { return (await readFile(join(profile, 'DevToolsActivePort'), 'utf8')).split('\n')[0]; } catch { return null; } }, 'Chrome startup');
  assert.match(activePort, /^\d+$/); debug = `http://127.0.0.1:${activePort}`;
  const version = await until(async () => { try { return await localFetch(`${debug}/json/version`).then(r => r.json()); } catch { return null; } }, 'CDP version readiness', 20000);
  control = await connect(version.webSocketDebuggerUrl);
  const commandLine = await control.call('Browser.getBrowserCommandLine');
  assert.ok(commandLine.arguments.includes(`--user-data-dir=${profile}`), 'P3_PROFILE_IDENTITY');
  evidence.chrome = version.Browser; evidence.cdp = version['Protocol-Version']; evidence.node = process.version;
  const page = await target(config.allowed);
  await until(() => page.child(`Boolean(document.getElementById('launcher')) && Boolean(document.getElementById('name')?.textContent)`), 'cross-site iframe initialized');
  await Promise.all(page.setup);
  assert.equal(await page.evaluate('location.origin'), config.allowed);
  assert.equal(await page.child('location.origin'), config.base);
  evidence.hostOrigin = config.allowed; evidence.frameOrigin = config.base; evidence.distinctSites = true;
  const loaderRequest = page.requests.find(r => r.url.endsWith('/static/widget/loader.js'));
  evidence.loaderFetchSite = await until(() => page.sites.find(s => s.id === loaderRequest?.id && s.sessionId === loaderRequest.sessionId)?.site, 'browser Sec-Fetch-Site');
  assert.equal(evidence.loaderFetchSite, 'cross-site', 'P3_NOT_CROSS_SITE');
  assert.equal(await page.child(`getComputedStyle(document.getElementById('launcher')).display!=='none'`), true, 'P3_HOST_CSS_INTRUSION');
  const hostResponse = page.responses.find(r => new URL(r.url).origin === config.allowed);
  const hostCsp = Object.entries(hostResponse.headers).find(([key]) => key.toLowerCase() === 'content-security-policy')?.[1];
  assert.ok(hostCsp.includes(`script-src ${config.base}`) && hostCsp.includes(`frame-src ${config.base}`), 'P3_HOST_CSP_MISSING');
  evidence.hostCsp = hostCsp;
  const before = await stats();
  await page.child(`document.getElementById('launcher').click();true`);
  await until(() => page.evaluate(`parseInt(document.querySelector('iframe').style.width)>72`), 'postMessage resize');
  assert.deepEqual(await stats(), before, 'P3_EAGER_SESSION');
  await submit(page); await readTurn(page, 2); await privacy(page);
  if (config.mode === 'S10') {
    evidence.storageAvailable = await page.child(`(()=>{try{return Boolean(JSON.parse(localStorage.getItem('clarus-widget:'+${JSON.stringify(config.publicId)}))?.token)}catch{return false}})()`);
    // A memory-only browser must rate before losing its anonymous credential.
    if (!evidence.storageAvailable) {
      await page.child(`document.querySelector('.feedback [data-feedback-action="positive"]').click();true`);
      await until(() => page.child(`document.querySelector('.feedback [data-feedback-action="positive"]').getAttribute('aria-pressed')==='true'`), 'real Feedback PUT');
    }
    evidence.feedbackMessageId = evidence.messageId;
    const persisted = await stats();
    const previousContexts = new Set([...page.contexts.values()].map(c => c.uniqueId));
    await page.call('Page.reload', { ignoreCache: true });
    // Page.reload acknowledges scheduling. Await a new iframe execution context
    // before reading DOM; the old document can still be visible meanwhile.
    await until(() => [...page.contexts.values()].some(c => c.origin === config.base && c.auxData?.isDefault && !previousContexts.has(c.uniqueId)), 'new iframe context after reload');
    await until(() => page.child(`Boolean(document.getElementById('name')?.textContent)`), 'reload initialization');
    if (evidence.storageAvailable) {
      await until(() => page.child(`document.querySelectorAll('.message').length===2`), 'restored cross-site history');
      assert.equal(await page.child(`document.querySelector('.feedback [data-message-id]').dataset.messageId`), evidence.messageId);
      await page.child(`document.getElementById('launcher').click();true`);
      // Feedback after reload belongs to the same real pipeline response.
      await page.child(`document.querySelector('.feedback [data-feedback-action="positive"]').click();true`);
      await until(() => page.child(`document.querySelector('.feedback [data-feedback-action="positive"]')?.getAttribute('aria-pressed')==='true'`), 'Feedback after reload');
      evidence.reload = 'history-restored';
    } else {
      assert.equal(await page.child(`document.querySelectorAll('.message').length`), 0);
      evidence.reload = 'memory-fallback-new-draft';
    }
    assert.deepEqual(await stats(), persisted, 'P3_RELOAD_DUPLICATES');
    await privacy(page);
  } else {
    const persisted = await stats();
    const requestStart = page.requests.length;
    for (const sid of page.sessions) await page.call('Network.emulateNetworkConditions', { offline: true, latency: 0, downloadThroughput: 0, uploadThroughput: 0 }, sid);
    await submit(page);
    const failedPost = await until(() => {
      const post = page.requests.slice(requestStart).find(r => r.method === 'POST' && r.url.endsWith('/messages/'));
      return post && page.failures.find(f => f.id === post.id && f.sessionId === post.sessionId && f.error === 'net::ERR_INTERNET_DISCONNECTED');
    }, 'P3_REAL_NETWORK_EVENT_MISSING');
    await until(() => page.child(`!document.getElementById('send').disabled && document.getElementById('error').textContent.length>0`), 'offline visible error');
    evidence.offlineError = failedPost.error;
    evidence.offlineEvent = { requestId: failedPost.id, errorText: failedPost.error };
    assert.equal(await page.child(`document.querySelectorAll('.message').length===2 && !document.querySelector('.message.pending') && document.getElementById('question').value==='prazo matricula'`), true);
    assert.deepEqual(await stats(), persisted, 'P3_OFFLINE_REACHED_BACKEND'); evidence.offlineBackendUnchanged = true;
    for (const sid of page.sessions) await page.call('Network.emulateNetworkConditions', { offline: false, latency: 0, downloadThroughput: -1, uploadThroughput: -1 }, sid);
    const responseStart = page.responses.length;
    await page.child(`document.getElementById('refresh').click();true`);
    await until(() => page.responses.slice(responseStart).some(r => r.url.includes('/messages/?') && r.status === 200), 'restored network history GET');
    await until(() => page.child(`!document.getElementById('refresh').disabled && !document.getElementById('send').disabled`), 'recovery idle');
    assert.deepEqual(await stats(), persisted, 'P3_AUTOMATIC_REPLAY');
    assert.equal(page.requests.slice(requestStart).filter(r => r.method === 'POST' && r.url.endsWith('/messages/')).length, 1, 'P3_AUTOMATIC_REPLAY'); evidence.noReplay = true;
    await submit(page); await readTurn(page, 4);
    const denied = await target(config.scriptDenied);
    await until(() => denied.failures.some(f => f.blockedReason === 'csp'), 'P3_HOST_CSP_NOT_BLOCKED');
    assert.ok(denied.requests.some(r => r.url.endsWith('/static/widget/loader.js')));
    assert.ok(denied.logs.some(l => /script-src/.test(l)), 'P3_HOST_CSP_EVENT_MISSING');
    assert.equal(await denied.evaluate(`document.querySelectorAll('iframe').length`), 0);
    evidence.hostCspBlocked = true;
    const hostBlock = denied.failures.find(f => f.blockedReason === 'csp');
    evidence.hostCspEvent = { requestId: hostBlock.id, blockedReason: hostBlock.blockedReason, errorText: hostBlock.error };
    const ancestor = await target(config.ancestorDenied);
    await until(() => ancestor.logs.some(l => l.includes('frame-ancestors')), 'P3_FRAME_ANCESTORS_NOT_BLOCKED');
    const frame = ancestor.responses.find(r => r.url.includes('/widget/') && !r.url.includes('/static/'));
    const policy = frame && Object.entries(frame.headers).find(([key]) => key.toLowerCase() === 'content-security-policy')?.[1];
    assert.ok(policy?.includes('frame-ancestors') && policy.includes(config.allowed) && !policy.includes(config.ancestorDenied), 'P3_ANCESTOR_POLICY_MISSING');
    assert.equal(await ancestor.child(`Boolean(document.getElementById('launcher'))`), null);
    evidence.frameCsp = policy; evidence.frameAncestorsBlocked = true;
    evidence.frameAncestorsEvent = ancestor.logs.find(l => l.includes('frame-ancestors'));
    assert.deepEqual(denied.guardErrors, []); assert.deepEqual(ancestor.guardErrors, []);
  }
  assert.deepEqual(page.guardErrors, [], 'P3_REQUEST_GUARD_FAILED');
  evidence.requests = page.requests.filter(r => r.url.includes('/api/widget/')).map(r => ({ method: r.method, path: new URL(r.url).pathname, status: page.responses.find(s => s.id === r.id && s.sessionId === r.sessionId)?.status ?? 0 }));
  assert.ok(evidence.requests.some(r => r.method === 'POST' && r.path.endsWith('/sessions/') && r.status === 201));
  assert.ok(evidence.requests.some(r => r.method === 'POST' && r.path.endsWith('/messages/') && r.status === 201));
  console.log(`PASS ${config.mode}: real Chrome, HTTP, DOM, isolated storage and network evidence`);
} catch (error) {
  // D-13: the actually raised exception/check, separate from printed source.
  evidence.failure = { name: error.name, code: error.code ?? null, message: error.message, observedCheck: error.observedCheck ?? null };
  throw error;
} finally {
  // Popen handle + live PID, CDP port file and command-line profile all identify
  // this process. Never enumerate or terminate somebody else's Chrome.
  if (browser.pid && browser.exitCode === null && browser.signalCode === null) {
    if (activePort && control) {
      const currentPort = (await readFile(join(profile, 'DevToolsActivePort'), 'utf8')).split('\n')[0];
      assert.equal(currentPort, activePort, 'P3_CLEANUP_CDP_IDENTITY');
      const line = await control.call('Browser.getBrowserCommandLine');
      assert.ok(line.arguments.includes(`--user-data-dir=${profile}`), 'P3_CLEANUP_PROFILE_IDENTITY');
    }
    browser.kill();
    await until(() => browser.exitCode !== null || browser.signalCode !== null, 'owned Chrome shutdown', 8000);
  }
  for (const socket of sockets) socket.close();
  assert.equal(dirname(resolve(profile)), resolve(tmpdir()));
  assert.ok(basename(profile).startsWith('clarus-bk023-chrome-'));
  await rm(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
  evidence.cleanup = true;
  await writeFile(config.result, JSON.stringify(evidence, null, 2));
}
