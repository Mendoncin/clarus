import {errorMessage} from './api.js';
import {createPanelState, sections} from './state.js';

export function createPanelController({api, ui, state = createPanelState(), confirm = globalThis.confirm} = {}) {
  const current = (section, version) => state.section === section && state.versions[section] === version;
  const analyticsRequests = new Map();
  async function load() {
    const section = state.section;
    const version = state.versions[section] = (state.versions[section] || 0) + 1;
    ui.loading(section, true);
    if (section === 'analytics') { state.analytics = null; ui.analytics(null); ui.error(section, ''); }
    const methods = {'visao-geral': 'summary', documentos: 'documents', usuarios: 'users', feedbacks: 'feedback', analytics: 'analytics'};
    if (section === 'assistentes') { ui.loading(section, false); return; }
    let result;
    try {
      const filters = {...state.filters[section]};
      if (section === 'analytics') {
        const key = JSON.stringify(filters);
        if (!analyticsRequests.has(key)) analyticsRequests.set(key, api.analytics(filters).finally(() => analyticsRequests.delete(key)));
        result = await analyticsRequests.get(key);
      } else result = await api[methods[section]](filters);
    } catch { result = {ok: false, status: 0, kind: 'network'}; }
    if (!current(section, version)) return;
    ui.loading(section, false);
    if (!result.ok) { ui.error(section, errorMessage(result)); return; }
    ui.error(section, '');
    if (section === 'analytics') { state.analytics = result.data; ui.analytics(result.data); }
    else if (section === 'visao-geral') { state.summary = result.data; ui.summary(result.data); }
    else { state.pages[section] = result.data; ui.list(section, result.data, state); }
  }
  async function mutate(key, section, operation) {
    if (state.busy.has(key)) return;
    state.busy.add(key); ui.busy(key, true); ui.error(section, '');
    try { await operation(); }
    catch { ui.error(section, 'Resultado não confirmado. Atualize os dados antes de repetir a ação.'); }
    finally { state.busy.delete(key); ui.busy(key, false); }
  }
  async function refreshAfter(section) {
    // Only refresh the same section. Never navigate or replace another form.
    if (state.section === section) await load();
  }
  function message(section, result, success) {
    if (!result.ok) { ui.error(section, errorMessage(result)); return false; }
    ui.notice(section, success); return true;
  }
  const controller = {
    state,
    async start(section = 'visao-geral') {
      const me = await api.me();
      if (!me.ok || me.data.role !== 'admin') { ui.error('global', 'Acesso administrativo indisponível.'); return; }
      state.me = me.data; ui.account(me.data);
      // Existing Assistant list pagination, without trusting server-provided next URLs.
      let page = 1; const assistants = [];
      do {
        const result = await api.assistants({page, size: 100});
        if (!result.ok) { ui.error('global', 'Não foi possível carregar Assistentes. Atualize a página.'); break; }
        assistants.push(...result.data.results);
        if (!result.data.next) break;
        page++;
      } while (page <= 100);
      state.assistants = assistants; ui.assistants(assistants);
      await controller.select(section);
    },
    async select(section) {
      if (!sections.includes(section)) section = 'visao-geral';
      // Invalidate responses from the section just left, including leave-and-return races.
      state.versions[state.section] = (state.versions[state.section] || 0) + 1;
      state.section = section; ui.section(section); await load();
    },
    refresh: load,
    analyticsDraft(filters) {
      state.filters.analytics = {period: '30d', assistant: '', start: '', end: '', ...filters};
      state.versions.analytics = (state.versions.analytics || 0) + 1;
      state.analytics = null; ui.analytics(null); ui.loading('analytics', false); ui.error('analytics', '');
    },
    async filter(section, filters) { state.filters[section] = {...state.filters[section], ...filters, ...(section === 'analytics' ? {} : {page: 1})}; await load(); },
    async page(delta) {
      const section = state.section, filters = state.filters[section];
      if (!filters) return;
      const page = filters.page + delta;
      if (page < 1 || (delta > 0 && !state.pages[section]?.next)) return;
      filters.page = page; await load();
    },
    newDocument() { if (state.busy.has('document-create')) return; state.createdDocument = null; ui.documentCreated(null); },
    createDocument(data, file) {
      return mutate('document-create', 'documentos', async () => {
        if (state.createdDocument) { ui.error('documentos', 'O Documento já foi criado. Utilize o upload na lista ou inicie outro Documento explicitamente.'); return; }
        const result = await api.createDocument(data);
        if (!message('documentos', result, 'Documento criado.')) return;
        state.createdDocument = result.data; ui.documentCreated(result.data);
        if (file) {
          const upload = await api.upload(result.data.id, file);
          if (!upload.ok) {
            await refreshAfter('documentos');
            ui.error('documentos', `Documento criado (#${result.data.id}); upload não confirmado. Atualize a lista e use “Enviar arquivo” neste Documento se ele continuar pendente sem arquivo. ${errorMessage(upload)}`);
            return;
          }
          ui.notice('documentos', 'Documento e arquivo recebidos. O processamento pode ser assíncrono; atualize o estado.');
        }
        await refreshAfter('documentos');
      });
    },
    upload(document, file) {
      return mutate(`document-${document.id}`, 'documentos', async () => {
        const result = await api.upload(document.id, file);
        if (message('documentos', result, 'Arquivo recebido. Atualize para acompanhar o processamento.')) await refreshAfter('documentos');
      });
    },
    process(document) {
      return mutate(`document-${document.id}`, 'documentos', async () => {
        const warnings = {
          ready: 'Reprocessar pode remover temporariamente o Documento dos resultados de busca até a conclusão da indexação. Isso não garante corrigir falhas de indexação. Continuar?',
          processing: 'O processamento pode ainda estar em andamento. O estado antigo não comprova falha no processamento. Reiniciar deliberadamente o processamento?',
        };
        if (!await confirm(warnings[document.status] || 'Solicitar processamento deste Documento? A execução pode ser assíncrona.')) return;
        const result = await api.process(document.id);
        if (message('documentos', result, 'Processamento solicitado. Atualize para acompanhar o estado.')) await refreshAfter('documentos');
      });
    },
    deleteDocument(document) {
      return mutate(`document-${document.id}`, 'documentos', async () => {
        if (!await confirm(`Excluir “${document.name}”? A exclusão remove seu conteúdo, arquivo e trechos indexados associados.`)) return;
        const result = await api.deleteDocument(document.id);
        if (message('documentos', result, 'Documento excluído.')) {
          state.filters.documentos.page = 1;
          await refreshAfter('documentos');
        }
      });
    },
    async download(document) {
      return mutate(`document-${document.id}`, 'documentos', async () => {
        const result = await api.download(document.id);
        if (message('documentos', result, 'Download autorizado.')) ui.download(result.data, document.file.original_name);
      });
    },
    selectAssistant(id) {
      state.selectedAssistant = state.assistants.find(a => String(a.id) === String(id)) || null;
      ui.assistantForm(state.selectedAssistant);
    },
    saveAssistant(data) {
      return mutate('assistant-save', 'assistentes', async () => {
        const selected = state.selectedAssistant;
        if (!selected) return;
        if (data.widget_enabled && !selected.widget_enabled && !await confirm('Publicar o Widget disponibiliza a base configurada a visitantes anônimos e pode expor nomes de documentos-fonte. Confirmar publicação?')) return;
        const result = await api.saveAssistant(selected.id, data);
        if (!message('assistentes', result, 'Configuração persistida.')) return;
        Object.assign(selected, result.data);
        // Respect a selection changed while saving; never overwrite another draft.
        if (state.selectedAssistant?.id === selected.id) ui.assistantSaved(selected);
      });
    },
    createUser(data) {
      return mutate('user-create', 'usuarios', async () => {
        const result = await api.createUser(data);
        if (!message('usuarios', result, 'Conta criada.')) return;
        ui.userCreated(result.data.user);
        await refreshAfter('usuarios');
        const invitation = result.data.invitation;
        const text = `Conta criada (#${result.data.user.id}). ${invitation.detail}`;
        if (invitation.status === 'handed_off') ui.notice('usuarios', text);
        else ui.error('usuarios', text);
      });
    },
    saveUser(user, data) {
      return mutate(`user-${user.id}`, 'usuarios', async () => {
        const changedAccess = (data.role !== user.role || data.is_active !== user.is_active);
        if (changedAccess && !await confirm('Confirmar alteração do papel/acesso desta conta? A desativação encerra o acesso, preservando o histórico.')) return;
        const result = await api.saveUser(user.id, data);
        if (message('usuarios', result, 'Usuário atualizado.')) await refreshAfter('usuarios');
      });
    },
    invite(user) {
      return mutate(`user-${user.id}`, 'usuarios', async () => {
        if (!await confirm(`Enviar convite de primeiro acesso para ${user.email}? Disponível apenas para conta ativa sem senha definida. O link será enviado por e-mail; nenhum token será exibido.`)) return;
        const result = await api.invite(user.id);
        if (!result.ok) { ui.error('usuarios', errorMessage(result)); return; }
        if (result.data.status === 'handed_off') ui.notice('usuarios', result.data.detail);
        else ui.error('usuarios', result.data.detail);
      });
    },
  };
  return controller;
}
