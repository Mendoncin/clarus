// Drive the running demonstration in a real Chromium browser. Node only, no npm.
// Needs Node 22 or newer.
// Usage: CLARUS_BROWSER=/usr/bin/google-chrome node deploy/demo/browser_check.mjs [screenshot-dir]
// Wait a minute between runs: the real message limits stay active.
// It adds one document per institution, one assistant and a few conversations.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { homedir, tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const shots = process.argv[2];
const home = process.env.CLARUS_DEMO_HOME
  || join(process.env.XDG_STATE_HOME || join(homedir(), '.local/state'), 'clarus-demo');
const secrets = Object.fromEntries((await readFile(join(home, 'demo.env'), 'utf8')).trim().split('\n').map(line => {
  const at = line.indexOf('='); return [line.slice(0, at), line.slice(at + 1)];
}));
const { upload } = JSON.parse(await readFile(join(here, 'calibration.json'), 'utf8'));
const CLARUS = `http://localhost:${process.env.DEMO_API_PORT || 18080}`;
const HOST_PAGE = `http://localhost:${process.env.DEMO_HOST_PAGE_PORT || 18081}`;
const LABEL = '[Resposta sintética da demonstração';
const FALLBACK = 'Não encontrei informação suficiente';
const TENANTS = {
  universidade: {
    name: 'Universidade Aurora', assistant: 'Assistente Acadêmico', color: 'rgb(31, 78, 121)',
    own: ['Qual é o horário de atendimento?', '8h às 20h'], foreign: 'Quantos dias de férias eu tenho?',
  },
  empresa: {
    name: 'Empresa Horizonte', assistant: 'Assistente de RH', color: 'rgb(122, 62, 18)',
    own: ['Qual é o horário de atendimento?', '9h às 17h'], foreign: 'Quando são as provas finais?',
  },
};
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
const js = JSON.stringify;
const done = name => console.log(`ok    ${name}`);

async function until(check, label, timeout = 20000) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    const result = await check();
    if (result) return result;
    await pause(100);
  }
  throw new Error(`Tempo esgotado: ${label}`);
}

async function connect(url) {
  const socket = new WebSocket(url);
  await new Promise((resolve, reject) => {
    socket.addEventListener('open', resolve, { once: true });
    socket.addEventListener('error', reject, { once: true });
  });
  let sequence = 0;
  const pending = new Map(); const contexts = new Map(); const problems = []; const assets = new Set();
  socket.addEventListener('message', event => {
    const { id, method, params, error, result } = JSON.parse(event.data);
    if (id) { const call = pending.get(id); pending.delete(id); error ? call.reject(Error(error.message)) : call.resolve(result); }
    if (method === 'Runtime.executionContextsCleared') contexts.clear();
    if (method === 'Runtime.executionContextDestroyed') contexts.delete(params.executionContextId);
    if (method === 'Runtime.executionContextCreated') contexts.set(params.context.id, params.context);
    if (method === 'Runtime.exceptionThrown') problems.push(params.exceptionDetails.text);
    if (method === 'Log.entryAdded' && params.entry.level === 'error'
      // Clarus has no favicon. Browsers ask for one on their own.
      && !params.entry.url?.endsWith('/favicon.ico')) problems.push(`${params.entry.text} ${params.entry.url || ''}`);
    if (method === 'Page.javascriptDialogOpening') call('Page.handleJavaScriptDialog', { accept: true });
    if (method === 'Network.responseReceived' && params.response.url.startsWith(`${CLARUS}/static/`)) {
      if (params.response.status === 200) assets.add(new URL(params.response.url).pathname);
      else problems.push(`${params.response.status} ${params.response.url}`);
    }
  });
  const call = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++sequence; pending.set(id, { resolve, reject }); socket.send(js({ id, method, params }));
  });
  const run = async (expression, contextId) => {
    const answer = await call('Runtime.evaluate', { expression, contextId, returnByValue: true, awaitPromise: true });
    if (answer.exceptionDetails) throw Error(answer.exceptionDetails.exception?.description || answer.exceptionDetails.text);
    return answer.result.value;
  };
  // Navigation replaces contexts, so a read that races with it simply retries.
  const read = expression => run(expression).catch(() => null);
  const frame = async expression => {
    const context = [...contexts.values()].find(item => item.origin === CLARUS && item.auxData?.isDefault);
    return context ? run(expression, context.id).catch(() => null) : null;
  };
  for (const domain of ['Page', 'Runtime', 'Log', 'Network', 'DOM']) await call(`${domain}.enable`);
  const open = async url => { await call('Page.navigate', { url }); await until(() => read(`location.href.startsWith(${js(url.split('#')[0])}) && document.readyState === 'complete'`), url); };
  const shot = async name => {
    if (!shots) return;
    const { data } = await call('Page.captureScreenshot', { format: 'png' });
    await writeFile(join(shots, `${name}.png`), Buffer.from(data, 'base64'));
  };
  return { call, run, read, frame, open, shot, problems, assets };
}

const signIn = async (page, path, field, email, password, landed) => {
  await page.open(CLARUS + path);
  await page.run(`document.querySelector('[name=${field}]').value=${js(email)};document.querySelector('[name=password]').value=${js(password)};document.querySelector('[name=password]').form.requestSubmit();true`);
  await until(() => page.read(`location.pathname === ${js(landed)} && document.readyState === 'complete'`), `login ${email}`);
};
const signOut = async page => {
  await page.run(`document.querySelector('form[action="/logout/"]').requestSubmit();true`);
  await until(() => page.read(`location.pathname === '/login/'`), 'logout');
};
const pick = (page, name) => until(() => page.read(`(() => {
  const select = document.getElementById('assistant');
  const option = [...select.options].find(item => item.textContent === ${js(name)});
  if (!option || select.disabled) return false;
  select.value = option.value; select.dispatchEvent(new Event('change')); return true; })()`), `assistente ${name}`);
const ask = async (page, question) => {
  await until(() => page.read(`!document.getElementById('send').disabled`), 'chat pronto');
  const before = await page.read(`document.querySelectorAll('.message-assistant').length`);
  await page.run(`document.getElementById('question').value=${js(question)};document.getElementById('composer').requestSubmit();true`);
  return until(() => page.read(`(() => { const all=document.querySelectorAll('.message-assistant');
    return all.length > ${before} && !document.querySelector('.message.pending') ? all[all.length-1].innerText : null; })()`), `resposta: ${question}`);
};

async function tenant(page, key, data) {
  const prefix = `DEMO_${key.toUpperCase()}`;
  await signIn(page, '/login/', 'username', `admin@${key}.example`, secrets[`${prefix}_ADMIN_PASSWORD`], '/chat/');
  assert.notEqual(await page.run(`getComputedStyle(document.querySelector('.workspace')).display`), 'block', 'CSS do Chat aplicado');
  done(`${key}: login e CSS do Chat`);

  await page.open(`${CLARUS}/painel/#visao-geral`);
  await until(() => page.read(`document.getElementById('summary-metrics').children.length > 0`), 'resumo');
  assert.match(await page.run(`document.getElementById('institution-name').textContent`), new RegExp(data.name));
  await page.shot(`${key}-painel`);
  await page.run(`location.hash='assistentes';true`);
  await until(() => page.read(`(() => { const s=document.getElementById('assistant-selection');
    const o=[...s.options].find(x => x.textContent.includes(${js(data.assistant)})); if(!o) return false;
    s.value=o.value; s.dispatchEvent(new Event('change',{bubbles:true}));
    return document.getElementById('assistant-name').value === ${js(data.assistant)}; })()`), 'assistente no Painel');
  assert.equal(await page.run(`document.getElementById('assistant-widget').checked`), true);
  done(`${key}: Painel, resumo e assistente configurado`);

  const file = upload[key];
  await page.run(`location.hash='documentos';true`);
  const card = `[...document.querySelectorAll('#documentos-list [data-card-id]')].find(x => x.textContent.includes(${js(file.name)}))`;
  await until(() => page.read(`document.querySelectorAll('#documentos-list [data-card-id]').length >= 3`), 'lista de documentos');
  if (!await page.read(`Boolean(${card})`)) {
    await page.open(`${CLARUS}/chat/`); await pick(page, data.assistant);
    assert.match(await ask(page, file.question), new RegExp(FALLBACK));
    done(`${key}: tema ausente antes do envio`);
    await page.open(`${CLARUS}/painel/#documentos`);
    await until(() => page.read(`[...document.getElementById('document-assistant').options].some(x => x.textContent.includes(${js(data.assistant)}))`), 'formulário');
    const { root } = await page.call('DOM.getDocument');
    const { nodeId } = await page.call('DOM.querySelector', { nodeId: root.nodeId, selector: '#document-file' });
    await page.call('DOM.setFileInputFiles', { nodeId, files: [join(here, 'documents/upload', file.file)] });
    await page.run(`(() => { document.getElementById('document-name').value=${js(file.name)};
      const s=document.getElementById('document-assistant'); s.value=[...s.options].find(x => x.textContent.includes(${js(data.assistant)})).value;
      document.getElementById('document-create').requestSubmit(); return true; })()`);
  }
  await until(async () => {
    if (await page.read(`Boolean(${card}?.textContent.includes('Estado: Pronto'))`)) return true;
    await page.read(`document.getElementById('documentos-refresh').click()`); await pause(700); return false;
  }, 'documento Pronto', 60000);
  await page.shot(`${key}-documentos`);
  done(`${key}: envio pelo Painel e estado Pronto`);

  await page.open(`${CLARUS}/chat/`); await pick(page, data.assistant);
  // READY precedes indexing by a moment, so the first answer may still be a fallback.
  // The pause keeps this loop under the real limit of 10 messages per minute.
  await until(async () => (await ask(page, file.question)).includes(file.expected) || pause(5000), 'documento enviado respondido', 25000);
  const answer = await ask(page, data.own[0]);
  assert.ok(answer.includes(LABEL) && answer.includes(data.own[1]) && answer.includes('Fontes'), answer);
  assert.match(await ask(page, data.foreign), new RegExp(FALLBACK));
  done(`${key}: respostas próprias com fonte e fallback para a outra instituição`);

  await page.run(`document.querySelector('[data-feedback-action=positive]').click();true`);
  await until(() => page.read(`document.querySelector('[data-feedback-action=positive]').getAttribute('aria-pressed') === 'true'`), 'feedback');
  await page.shot(`${key}-chat`);
  const conversation = await page.run(`new URL(location.href).searchParams.get('conversation')`);
  const total = await page.run(`document.querySelectorAll('.message').length`);
  await page.open(`${CLARUS}/chat/?conversation=${conversation}`);
  await until(() => page.read(`document.querySelectorAll('.message').length === ${total}`), 'histórico');
  assert.equal(await page.run(`document.querySelector('[data-feedback-action=positive]').getAttribute('aria-pressed')`), 'true');
  done(`${key}: histórico e feedback persistidos`);

  await page.open(`${CLARUS}/painel/#feedbacks`);
  await until(() => page.read(`document.querySelectorAll('#feedbacks-list [data-card-id], #feedbacks-list > *').length > 0`), 'feedback no Painel');
  await page.run(`location.hash='analytics';true`);
  await until(() => page.read(`document.getElementById('analytics-metrics').textContent.length > 50`), 'Analytics');
  await page.shot(`${key}-analytics`);
  done(`${key}: feedback visível no Painel`);
  return conversation;
}

async function widget(page, key, data) {
  await page.open(`${HOST_PAGE}/${key}/`);
  await until(() => page.frame(`document.getElementById('greeting')?.textContent.length > 0`), 'Widget carregado');
  assert.equal(await page.frame(`getComputedStyle(document.documentElement).getPropertyValue('--widget-primary').length > 0 && getComputedStyle(document.getElementById('launcher')).backgroundColor`), data.color);
  // Chrome only lets the cross-origin iframe take focus after a real user gesture.
  const origin = await page.run(`(() => { const box = document.querySelector('iframe').getBoundingClientRect(); return [box.x, box.y]; })()`);
  const center = await page.frame(`(() => { const box = document.getElementById('launcher').getBoundingClientRect(); return [box.x + box.width / 2, box.y + box.height / 2]; })()`);
  for (const type of ['mousePressed', 'mouseReleased']) {
    await page.call('Input.dispatchMouseEvent', { type, x: origin[0] + center[0], y: origin[1] + center[1], button: 'left', clickCount: 1 });
  }
  await until(() => page.frame(`document.activeElement?.id === 'question'`), 'Widget aberto com foco na pergunta');
  const send = async question => {
    const before = await page.frame(`document.querySelectorAll('.message.assistant').length`);
    await page.frame(`document.getElementById('question').value=${js(question)};document.getElementById('question').dispatchEvent(new Event('input'));document.getElementById('composer').requestSubmit();true`);
    return until(() => page.frame(`(() => { const all=document.querySelectorAll('.message.assistant'); return all.length > ${before} ? all[all.length-1].innerText : null; })()`), `Widget: ${question}`);
  };
  assert.ok((await send(data.own[0])).includes(data.own[1]));
  assert.ok((await send(data.foreign)).includes(FALLBACK));
  await page.frame(`document.querySelector('[data-feedback-action=negative]').click();true`);
  await until(() => page.frame(`document.querySelector('[data-feedback-action=negative]').getAttribute('aria-pressed') === 'true'`), 'feedback do Widget');
  await page.shot(`${key}-widget`);
  done(`${key}: Widget na origem permitida, com resposta, fallback e feedback`);
}

const profile = await mkdtemp(join(tmpdir(), 'clarus-demo-browser-'));
const browser = spawn(process.env.CLARUS_BROWSER || 'chromium', ['--headless=new', '--no-first-run', '--no-default-browser-check',
  '--disable-background-networking', '--window-size=1280,900', '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank'], { stdio: 'ignore' });
let failure;
browser.on('error', error => { failure = error; });
const closed = new Promise(resolve => browser.on('close', resolve));
try {
  const port = await until(async () => {
    if (failure) throw failure;
    return readFile(join(profile, 'DevToolsActivePort'), 'utf8').then(text => text.split('\n')[0], () => null);
  }, 'navegador');
  const tab = async () => connect((await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: 'PUT' }).then(r => r.json())).webSocketDebuggerUrl);
  const page = await tab();
  const conversations = {};
  for (const [key, data] of Object.entries(TENANTS)) {
    conversations[key] = await tenant(page, key, data);
    if (key === 'empresa') {
      const status = await page.run(`fetch('/api/conversations/${conversations.universidade}/messages/').then(r => r.status)`);
      assert.equal(status, 404); done('conversa da universidade invisível para a empresa');
      page.problems.splice(0, page.problems.length, ...page.problems.filter(text => !text.includes(conversations.universidade)));
    }
    await signOut(page);
  }

  // D60: additional assistants come from the Django Admin.
  const extra = 'Assistente criado no Admin';
  await signIn(page, '/admin/login/?next=/admin/', 'username', 'operador@demo.example', secrets.DEMO_OPERATOR_PASSWORD, '/admin/');
  await page.open(`${CLARUS}/admin/assistants/assistant/`);
  if (!await page.run(`document.body.innerText.includes(${js(extra)})`)) {
    await page.open(`${CLARUS}/admin/assistants/assistant/add/`);
    await page.run(`(() => { document.getElementById('id_name').value=${js(extra)}; const s=document.getElementById('id_institution');
      s.value=[...s.options].find(x => x.textContent.includes('Empresa Horizonte')).value; s.form.querySelector('[name=_save]').click(); return true; })()`);
    await until(() => page.read(`location.pathname === '/admin/assistants/assistant/' && document.body.innerText.includes(${js(extra)})`), 'assistente criado');
  }
  await page.shot('admin');
  await page.run(`document.getElementById('logout-form').requestSubmit();true`);
  await until(() => page.read(`!document.getElementById('logout-form')`), 'saída do Admin');
  await signIn(page, '/login/', 'username', 'member@empresa.example', secrets.DEMO_EMPRESA_MEMBER_PASSWORD, '/chat/');
  await pick(page, extra);
  assert.equal(await page.run(`document.querySelector('a[href="/painel/"]')`), null, 'membro não vê o Painel');
  await signOut(page);
  done('assistente criado no Admin aparece no Chat do membro');

  for (const [key, data] of Object.entries(TENANTS)) await widget(page, key, data);
  for (const asset of ['web/js/main.js', 'web/js/panel/main.js', 'web/chat.css', 'web/panel.css', 'widget/loader.js', 'widget/js/main.js', 'widget/widget.css', 'admin/css/base.css'])
    assert.ok(page.assets.has(`/static/${asset}`), `estático carregado: ${asset}`);
  assert.deepEqual(page.problems, [], 'console sem erros');
  done(`${page.assets.size} arquivos estáticos carregados, console sem erros`);

  const denied = await tab();
  await denied.call('Page.navigate', { url: `${HOST_PAGE.replace('localhost', '127.0.0.1')}/empresa/` });
  await until(() => denied.problems.some(text => text.includes('frame-ancestors')), 'bloqueio por frame-ancestors');
  assert.equal(await denied.frame('1'), null);
  done('Widget bloqueado em origem não permitida');
} finally {
  browser.kill();
  await closed;
  await rm(profile, { recursive: true, force: true, maxRetries: 5 });
}
