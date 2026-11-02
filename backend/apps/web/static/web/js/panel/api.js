import {positiveId} from '../api.js';
const pageNumber = value => positiveId(value) ?? 1;
const pageSize = value => Math.min(100, pageNumber(value));

const codes = new Set(['self_modification_forbidden', 'last_institution_admin', 'invitation_ineligible', 'file_conflict', 'file_missing', 'file_blob_missing', 'storage_unavailable']);
const fields = new Set(['email', 'first_name', 'last_name', 'role', 'is_active', 'name', 'description', 'assistant', 'file', 'status', 'system_prompt', 'widget_allowed_origins', 'widget_primary_color', 'widget_greeting', 'widget_enabled', 'period', 'start', 'end']);
export function errorMessage(result) {
  const messages = {
    self_modification_forbidden: 'Você não pode remover seu próprio acesso administrativo.',
    last_institution_admin: 'Mantenha ao menos um administrador ativo com senha definida.',
    invitation_ineligible: 'O convite exige uma conta ativa que ainda não definiu senha.',
    file_conflict: 'O estado do Documento não permite este upload. Atualize a lista.',
    file_blob_missing: 'Arquivo indisponível. Solicite apoio à operação Clarus.',
    storage_unavailable: 'Armazenamento indisponível. Verifique o estado antes de tentar novamente.',
  };
  if (messages[result.code]) return messages[result.code];
  const statuses = {400: 'Revise os campos informados.', 401: 'Sua sessão expirou. Acesse o login.', 403: 'Acesso negado ou sessão não validada. Atualize a página.', 404: 'Recurso ou página indisponível. Atualize a lista.', 409: 'A operação conflita com o estado atual. Atualize a lista.', 429: 'Limite de operações atingido. Aguarde antes de uma nova tentativa.'};
  if (result.kind === 'timeout' && !result.uncertain) return 'A consulta demorou além do esperado. Atualize para tentar novamente.';
  if (result.kind === 'network' && !result.uncertain) return 'Não foi possível conectar. Verifique sua conexão e atualize.';
  if (result.uncertain) return 'Resultado não confirmado. Atualize a lista e verifique o estado antes de repetir a ação. Nenhuma tentativa automática foi feita.';
  const labels = {email: 'e-mail', file: 'arquivo', assistant: 'Assistente', name: 'nome', widget_allowed_origins: 'origens permitidas', widget_primary_color: 'cor do Widget', system_prompt: 'instruções', period: 'período', start: 'data inicial', end: 'data final'};
  const suffix = result.fields?.length ? ` Campos: ${result.fields.map(f => labels[f] || f).join(', ')}.` : '';
  return (statuses[result.status] || 'Não foi possível concluir. Tente atualizar os dados.') + suffix;
}
export function createPanelApi({fetchImpl = globalThis.fetch, csrfToken = '', timeoutMs = 30000, setTimer = setTimeout, clearTimer = clearTimeout} = {}) {
  async function request(path, {method = 'GET', body, multipart = false, binary = false} = {}) {
    const abort = new AbortController();
    let timedOut = false;
    const timer = setTimer(() => { timedOut = true; abort.abort(); }, timeoutMs);
    const unsafe = !['GET', 'HEAD'].includes(method);
    try {
      const headers = {Accept: binary ? '*/*' : 'application/json'};
      if (unsafe) headers['X-CSRFToken'] = csrfToken;
      if (body !== undefined && !multipart) headers['Content-Type'] = 'application/json';
      const response = await fetchImpl(path, {method, credentials: 'same-origin', headers, signal: abort.signal, ...(body === undefined ? {} : {body: multipart ? body : JSON.stringify(body)})});
      let data = null;
      if (binary && response.ok) data = await response.blob();
      else if (response.status !== 204) { try { data = await response.json(); } catch { /* Never render HTML error bodies. */ } }
      if (timedOut) return {ok: false, status: 0, kind: 'timeout', uncertain: unsafe};
      if (!response.ok) return {ok: false, status: response.status, code: codes.has(data?.code) ? data.code : null, fields: data && typeof data === 'object' ? Object.keys(data).filter(f => fields.has(f)) : [], uncertain: unsafe && response.status >= 500};
      if (response.status !== 204 && data === null) return {ok: false, status: response.status, uncertain: unsafe};
      return {ok: true, data};
    } catch {
      return {ok: false, status: 0, kind: timedOut ? 'timeout' : 'network', uncertain: unsafe};
    } finally { clearTimer(timer); }
  }
  const id = value => { const parsed = positiveId(value); if (!parsed) throw new TypeError('Invalid resource ID'); return parsed; };
  function query({page = 1, size = 20, status, assistant, rating} = {}) {
    const params = new URLSearchParams({page: pageNumber(page), page_size: pageSize(size)});
    if (status) params.set('status', status);
    if (assistant) params.set('assistant', id(assistant));
    if (rating) params.set('rating', rating);
    return params.toString();
  }
  return {
    me: () => request('/api/me/'),
    summary: () => request('/api/institution/summary/'),
    analytics: ({period = '30d', assistant, start, end} = {}) => {
      const params = new URLSearchParams();
      if (period === 'custom') { params.set('start', start || ''); params.set('end', end || ''); }
      else params.set('period', period);
      if (assistant) params.set('assistant', id(assistant));
      return request(`/api/institution/analytics/?${params}`);
    },
    documents: filters => request(`/api/documents/?${query(filters)}`),
    createDocument: body => request('/api/documents/', {method: 'POST', body}),
    upload: (document, file) => { const body = new FormData(); body.append('file', file); return request(`/api/documents/${id(document)}/file/`, {method: 'POST', body, multipart: true}); },
    download: document => request(`/api/documents/${id(document)}/file/`, {binary: true}),
    deleteDocument: document => request(`/api/documents/${id(document)}/`, {method: 'DELETE'}),
    process: document => request(`/api/documents/${id(document)}/process/`, {method: 'POST'}),
    assistants: filters => request(`/api/assistants/?${query(filters)}`),
    saveAssistant: (assistant, body) => request(`/api/assistants/${id(assistant)}/`, {method: 'PATCH', body}),
    users: filters => request(`/api/institution/users/?${query(filters)}`),
    createUser: body => request('/api/institution/users/', {method: 'POST', body}),
    saveUser: (user, body) => request(`/api/institution/users/${id(user)}/`, {method: 'PATCH', body}),
    invite: user => request(`/api/institution/users/${id(user)}/invite/`, {method: 'POST', body: {}}),
    feedback: filters => request(`/api/feedback/?${query(filters)}`),
  };
}
