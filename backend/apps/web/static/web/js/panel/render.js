import {renderCohortReport} from './cohort-render.js';

export const statusLabels = {pending: 'Pendente', processing: 'Em processamento', ready: 'Pronto', failed: 'Falhou'};
export const processingErrors = {
  corrupted_file: 'Arquivo corrompido. Verifique o arquivo original.',
  encrypted_file: 'Arquivo protegido por senha. Prepare uma cópia autorizada sem criptografia.',
  invalid_encoding: 'Codificação inválida. Prepare o arquivo de texto em UTF-8.',
  unsupported_format: 'Formato não suportado. Utilize PDF, DOCX ou TXT.',
  no_extractable_text: 'Não foi encontrado texto extraível. Verifique se o arquivo contém texto selecionável.',
  file_missing: 'Arquivo não encontrado. Solicite apoio à operação Clarus.',
  storage_unavailable: 'Armazenamento temporariamente indisponível. Solicite apoio se o problema persistir.',
  internal_error: 'O processamento não foi concluído. Solicite apoio se o problema persistir.',
};
export const reasons = {
  processing_failed: 'Falha no processamento. Confira a descrição segura e o arquivo antes de reprocessar.',
  pending_without_file: 'Documento pendente sem arquivo. Envie o arquivo para este Documento.',
  potentially_stuck: 'Processamento possivelmente parado. Atualize o estado; o tempo decorrido não comprova falha.',
  ready_without_chunks: 'Documento pronto, mas sem trechos indexados. Atualize e solicite apoio se persistir. Reprocessar não garante correção.',
  assistant_inactive: 'Assistente inativo. Confira a configuração e ative apenas se autorizado.',
  integration_inactive: 'Integração inativa. Verifique com o responsável pela integração antes de solicitar sua ativação.',
};
export function element(doc, tag, text, attrs = {}) {
  const node = doc.createElement(tag);
  if (text !== undefined && text !== null) node.textContent = String(text);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, String(value));
  return node;
}
const date = value => value ? new Date(value).toLocaleString('pt-BR') : 'Sem registro';
export function createPanelUI(doc = document) {
  const el = (tag, text, attrs) => element(doc, tag, text, attrs);
  const byId = id => doc.getElementById(id);
  let actions;
  const busy = new Set();
  const caches = new Map();
  const button = (text, key, callback) => {
    const node = el('button', text, {type: 'button', 'data-busy': key});
    node.addEventListener('click', () => { if (!busy.has(key)) callback(); });
    return node;
  };
  const field = (form, label, name, value, type = 'text') => {
    const wrapper = el('div', null, {class: 'field'});
    const id = `${form.id}-${name}`;
    const input = el('input', null, {id, name, type, 'data-busy': form.dataset.busy});
    if (type === 'checkbox') input.checked = Boolean(value);
    else input.value = value || '';
    if (type === 'text') input.maxLength = 150;
    wrapper.append(el('label', label, {for: id}), input); form.append(wrapper);
    return input;
  };
  function documentCard(item, state) {
    const key = `document-${item.id}`;
    const card = el('article', null, {class: 'panel-card', 'aria-labelledby': `${key}-title`});
    card.append(el('h3', `${item.name} (#${item.id})`, {id: `${key}-title`}));
    card.append(el('p', `Assistente: ${state.assistants.find(a => a.id === item.assistant)?.name || `#${item.assistant}`}`));
    card.append(el('p', `Estado: ${statusLabels[item.status] || 'Indisponível'} · Atualizado: ${date(item.updated_at)}`));
    if (item.processing_error) card.append(el('p', processingErrors[item.processing_error] || 'Falha no processamento. Solicite apoio.', {class: 'error'}));
    if (!item.file) card.append(el('p', 'Sem arquivo enviado. O Documento foi preservado.'));
    else card.append(el('p', `Arquivo: ${item.file.original_name}`));
    if (item.status === 'ready') card.append(el('p', 'Pronto indica extração concluída; não comprova que há trechos indexados.', {class: 'muted'}));
    const controls = el('div', null, {class: 'actions'});
    if (item.file) {
      controls.append(button('Baixar arquivo', key, () => actions.download(item)), button('Processar / reprocessar', key, () => actions.process(item)));
    }
    controls.append(button('Excluir Documento', key, () => actions.deleteDocument(item)));
    card.append(controls);
    if (!item.file && item.status === 'pending') {
      const form = el('form', null, {id: `${key}-upload`, 'data-busy': key});
      const input = field(form, 'Arquivo PDF, DOCX ou TXT (até 20 MB)', 'file', '', 'file');
      input.accept = '.pdf,.docx,.txt'; input.required = true;
      form.append(el('button', 'Enviar arquivo', {type: 'submit', 'data-busy': key}));
      form.addEventListener('submit', event => { event.preventDefault(); if (!busy.has(key) && input.files[0]) actions.upload(item, input.files[0]); });
      card.append(form);
    } else if (item.file) card.append(el('p', 'Para utilizar outro arquivo, crie um novo Documento. Avalie as consequências antes de excluir o anterior.', {class: 'muted'}));
    return card;
  }
  function userCard(item, state) {
    const key = `user-${item.id}`;
    const card = el('article', null, {class: 'panel-card'});
    card.append(el('h3', item.email));
    card.append(el('p', `Criado: ${date(item.date_joined)} · Último login: ${date(item.last_login)}`));
    const form = el('form', null, {id: `${key}-form`, 'data-busy': key});
    field(form, 'Nome', 'first_name', item.first_name);
    field(form, 'Sobrenome', 'last_name', item.last_name);
    const roleId = `${key}-role`, role = el('select', null, {id: roleId, name: 'role', 'data-busy': key});
    role.append(el('option', 'Membro', {value: 'member'}), el('option', 'Administrador', {value: 'admin'})); role.value = item.role;
    const roleField = el('div', null, {class: 'field'}); roleField.append(el('label', 'Papel institucional', {for: roleId}), role); form.append(roleField);
    const active = field(form, 'Conta ativa', 'is_active', item.is_active, 'checkbox');
    if (item.id === state.me.id) {
      role.disabled = true; active.disabled = true;
      role.dataset.permanentDisabled = 'true'; active.dataset.permanentDisabled = 'true';
      form.append(el('p', 'Seu próprio acesso administrativo deve ser preservado.', {class: 'muted'}));
    }
    form.append(el('button', 'Salvar usuário', {type: 'submit', 'data-busy': key}));
    form.addEventListener('submit', event => { event.preventDefault(); if (busy.has(key)) return; actions.saveUser(item, {first_name: form.elements.first_name.value, last_name: form.elements.last_name.value, role: role.value, is_active: active.checked}); });
    card.append(form);
    if (item.is_active) card.append(button('Reenviar convite de primeiro acesso', key, () => actions.invite(item)));
    card.append(el('p', 'O reenvio só é permitido se a conta ainda não definiu senha. Não redefine uma senha existente.', {class: 'muted'}));
    return card;
  }
  function feedbackCard(item) {
    const card = el('article', null, {class: 'panel-card'});
    card.append(el('h3', item.rating === 'positive' ? 'Positiva' : 'Negativa'));
    card.append(el('p', `${item.assistant.name} · Canal: ${item.channel} · ${date(item.created_at)}`));
    card.append(el('p', item.comment || 'Sem comentário.', {class: 'comment'}));
    return card;
  }
  const ui = {
    bind(controller) { actions = controller; },
    account(me) { byId('institution-name').textContent = me.institution.name; },
    section(section) {
      for (const node of doc.querySelectorAll('[data-section]')) node.hidden = node.dataset.section !== section;
      for (const node of doc.querySelectorAll('[data-section-link]')) {
        if (node.dataset.sectionLink === section) node.setAttribute('aria-current', 'page'); else node.removeAttribute('aria-current');
      }
    },
    loading(section, loading) { if (section === 'analytics') byId('analytics-metrics').setAttribute('aria-busy', String(loading)); const node = byId(`${section}-loading`); if (node) node.textContent = loading ? 'Carregando…' : ''; },
    error(section, text) { const node = byId(`${section}-error`); if (node) node.textContent = text; },
    notice(section, text) { const node = byId(`${section}-notice`); if (node) node.textContent = text; },
    busy(key, value) {
      if (value) busy.add(key); else busy.delete(key);
      for (const node of doc.querySelectorAll('[data-busy]')) if (node.dataset.busy === key) {
        // aria-disabled keeps keyboard focus; controller guards duplicated actions.
        if (node.tagName === 'BUTTON') node.setAttribute('aria-disabled', String(value));
        else if (node.tagName !== 'FORM') node.disabled = value || node.dataset.permanentDisabled === 'true';
      }
    },
    assistants(items) {
      for (const node of doc.querySelectorAll('[data-assistant-select]')) {
        const previous = node.value;
        node.replaceChildren(el('option', node.id === 'assistant-selection' ? 'Selecione um Assistente' : 'Todos os Assistentes', {value: ''}));
        for (const item of items) node.append(el('option', item.name, {value: item.id}));
        node.value = previous;
      }
      const create = byId('document-assistant');
      if (create) create.firstElementChild.textContent = 'Selecione um Assistente';
    },
    analytics(data) {
      const root = byId('analytics-metrics'); root.replaceChildren();
      byId('analytics-window').textContent = '';
      byId('analytics-empty').textContent = '';
      byId('analytics-publication').textContent = '';
      if (!data) return;
      if (data.definitions_version === 5) return renderCohortReport(doc, data);
      const pending = data.publication?.state === 'not_published';
      const publicationStates = {not_published: 'Publicação pendente. O mês selecionado é elegível, mas ainda aguarda consolidação pela operação Clarus.', not_consolidated: 'Mês não consolidado.', withheld_by_policy: 'Divulgação bloqueada ou publicação incompatível com a política atual.'};
      byId('analytics-publication').textContent = publicationStates[data.publication?.state] || '';
      const f = data.quality.feedback;
      byId('analytics-window').textContent = `Mês UTC: ${data.month}. Atividade segue consolidação mensal; Feedback representa o estado atual das avaliações.`;
      const select = byId('analytics-month');
      if (select) {
        const months = [...new Set([data.month, ...data.available_months])].filter(m => /^[0-9]{4}-[0-9]{2}$/.test(m));
        select.replaceChildren(...months.map(m => el('option', m, {value: m})));
        select.value = data.month;
      }
      if (f.total === 0) byId('analytics-empty').textContent = 'Sem avaliações no mês';
      const percent = rate => rate === null ? '—' : `${new Intl.NumberFormat('pt-BR', {style: 'percent', maximumFractionDigits: 2}).format(rate)} de ${f.total} avaliações`;
      const states = {insufficient_data: 'Dados insuficientes', not_consolidated: 'Mês não consolidado', not_classified: 'Não classificado', withheld_by_policy: 'Divulgação bloqueada pela política'};
      const bands = {'30_99': '30–99', '100_249': '100–249', '250_499': '250–499', '500_999': '500–999', '1000_4999': '1 mil–4,9 mil', '5000_plus': '5 mil ou mais'};
      function protectedValue(metric) {
        if (pending) return 'Publicação pendente';
        if (metric?.state === 'band' && bands[metric.code] && metric.approximate === true) return `Aproximadamente ${bands[metric.code]}`;
        if (metric?.state === 'interval' && metric.approximate === true && Number.isInteger(metric.lower_percent) && metric.lower_percent % 5 === 0 && metric.lower_percent >= 0 && metric.upper_percent === metric.lower_percent + 5 && metric.upper_percent <= 100) return `Intervalo aproximado [${metric.lower_percent}%,${metric.upper_percent}%${metric.upper_inclusive ? ']' : ')'}`;
        return states[metric?.state] || 'Indicador indisponível';
      }
      function group(title, values) {
        const card = el('article', null, {class: 'panel-card'}); card.append(el('h2', title));
        const list = el('dl');
        for (const [label, value] of values) list.append(el('dt', label), el('dd', value));
        card.append(list); root.append(card);
      }
      group('Utilização', [['Conversas iniciadas', protectedValue(data.utilization.conversations_started)], ['Mensagens totais', protectedValue(data.utilization.messages)]]);
      group('Qualidade', [['Avaliações recebidas', f.total], ['Avaliações positivas', f.positive], ['Avaliações negativas', f.negative], ['Proporção positiva', percent(f.positive_rate)], ['Proporção negativa', percent(f.negative_rate)], ['Taxa de fallback', protectedValue(data.quality.fallback)]]);
      const names = {service_channels: 'Canais de atendimento', required_documents: 'Documentação exigida', deadlines: 'Prazos', procedures: 'Procedimentos', requirements: 'Requisitos'};
      const themes = pending ? [['Classificação temática', 'Publicação pendente']] : data.knowledge.state === 'classified' ? data.knowledge.themes.filter(t => names[t.category] && t.state === 'recurring').map(t => [names[t.category], 'Recorrente (indicação aproximada)']) : [['Classificação temática', states[data.knowledge.state] || 'Indicador indisponível']];
      group('Tipos de lacunas recorrentes', themes);
    },
    summary(data) {
      const metrics = byId('summary-metrics'); metrics.replaceChildren();
      const groups = [
        ['Assistentes', [['Total', data.assistants.total], ['Ativos', data.assistants.active], ['Inativos', data.assistants.inactive]]],
        ['Documentos', Object.entries(data.documents).map(([key, value]) => [{total: 'Total', pending: 'Pendentes', processing: 'Em processamento', ready: 'Prontos', failed: 'Falharam', pending_without_file: 'Pendentes sem arquivo', ready_without_chunks: 'Prontos sem trechos indexados', potentially_stuck: 'Possivelmente parados'}[key], value])],
        ['Integrações', [['Total', data.integrations.total], ['Ativas', data.integrations.active], ['Inativas', data.integrations.inactive]]],
        ['Feedback · últimos 30 dias', [['Positivos', data.feedback_30_days.positive], ['Negativos', data.feedback_30_days.negative], ['Total', data.feedback_30_days.total]]],
      ];
      for (const [title, values] of groups) {
        const card = el('article', null, {class: 'panel-card'}); card.append(el('h3', title));
        const list = el('dl');
        for (const [label, value] of values) list.append(el('dt', label), el('dd', value));
        card.append(list); metrics.append(card);
      }
      const attention = byId('summary-attention'); attention.replaceChildren();
      if (!data.attention.length) attention.append(el('p', 'Nenhum item de atenção nos estados verificados.'));
      for (const item of data.attention) {
        const card = el('article', null, {class: 'panel-card'});
        card.append(el('h3', item.name), el('p', reasons[item.reason] || 'Verifique o recurso institucional.'));
        if (item.assistant_name) card.append(el('p', `Assistente: ${item.assistant_name}`));
        card.append(el('p', `Atualizado: ${date(item.updated_at)}`));
        if (item.processing_error) card.append(el('p', processingErrors[item.processing_error] || 'Falha no processamento.'));
        if (item.resource !== 'integration') card.append(button(item.resource === 'document' ? 'Abrir Documentos' : 'Abrir Assistentes', `attention-${item.resource}-${item.id}`, () => {
          if (item.resource === 'assistant') actions.selectAssistant(item.id);
          globalThis.location.hash = item.resource === 'document' ? '#documentos' : '#assistentes';
        }));
        attention.append(card);
      }
      byId('summary-limitations').textContent = `Atenção: até 10 itens. Processamento é sinalizado após ${data.stuck_after_minutes} minutos sem atualização. Não confirma falha; atualize o estado antes de agir.`;
    },
    list(section, page, state) {
      const root = byId(`${section}-list`), active = doc.activeElement;
      const restore = root.contains(active) ? {id: active.id, key: active.closest('[data-card-id]')?.dataset.cardId, text: active.textContent, start: active.selectionStart, end: active.selectionEnd} : null;
      const old = caches.get(section) || new Map(), fresh = new Map(), nodes = [];
      for (const item of page.results) {
        const signature = JSON.stringify(item);
        const cached = old.get(item.id);
        const node = cached?.signature === signature ? cached.node : section === 'documentos' ? documentCard(item, state) : section === 'usuarios' ? userCard(item, state) : feedbackCard(item);
        node.dataset.cardId = String(item.id);
        fresh.set(item.id, {signature, node}); nodes.push(node);
      }
      if (!nodes.length) nodes.push(el('p', 'Nenhum registro encontrado.'));
      root.replaceChildren(...nodes); caches.set(section, fresh);
      if (restore) {
        const target = restore.id ? byId(restore.id) : [...root.querySelectorAll('button')].find(n => n.closest('[data-card-id]')?.dataset.cardId === restore.key && n.textContent === restore.text);
        if (target) { target.focus({preventScroll: true}); if (restore.start != null && target.type !== 'file') target.setSelectionRange?.(restore.start, restore.end); }
        else byId(`${section}-refresh`).focus({preventScroll: true});
      }
      byId(`${section}-page`).textContent = `Página ${state.filters[section].page} · ${page.count} registros`;
      byId(`${section}-previous`).disabled = state.filters[section].page <= 1;
      byId(`${section}-next`).disabled = !page.next;
      for (const key of busy) ui.busy(key, true);
    },
    documentCreated(item) {
      byId('document-create-button').disabled = Boolean(item);
      byId('document-created').textContent = item ? `Documento #${item.id} criado. Verifique o upload na lista antes de iniciar outro.` : '';
      if (!item) byId('document-create').reset();
    },
    assistantForm(item) {
      const form = byId('assistant-edit'); form.hidden = !item;
      if (!item) return;
      byId('assistant-selection').value = String(item.id);
      for (const name of ['name', 'description', 'system_prompt', 'widget_primary_color', 'widget_greeting']) form.elements[name].value = item[name] || '';
      for (const name of ['is_active', 'widget_enabled']) form.elements[name].checked = item[name];
      byId('assistant-widget-status').textContent = item.widget_enabled ? 'Widget publicado' : 'Widget não publicado';
      form.elements.widget_allowed_origins.value = item.widget_allowed_origins.join('\n');
    },
    assistantSaved() { /* Drafts are left intact, with persisted confirmation in aria-live. */ },
    userCreated() { byId('user-create').reset(); },
    download(blob, name) {
      const url = URL.createObjectURL(blob), link = el('a', 'Baixar', {href: url, download: name});
      doc.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    },
  };
  return ui;
}
