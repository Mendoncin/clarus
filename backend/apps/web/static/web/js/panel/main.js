import {createPanelApi} from './api.js';
import {createPanelController} from './controller.js';
import {createPanelUI} from './render.js';

const ui = createPanelUI(document);
const api = createPanelApi({csrfToken: document.querySelector('meta[name="csrf-token"]').content});
const panel = createPanelController({api, ui});
ui.bind(panel);
const byId = id => document.getElementById(id);
const values = form => Object.fromEntries(new FormData(form));
const section = () => location.hash.slice(1) || 'visao-geral';
window.addEventListener('hashchange', () => panel.select(section()));
for (const button of document.querySelectorAll('[data-refresh]')) button.addEventListener('click', () => panel.refresh());
for (const button of document.querySelectorAll('[data-page]')) button.addEventListener('click', () => panel.page(Number(button.dataset.page)));
byId('document-filters').addEventListener('submit', event => { event.preventDefault(); panel.filter('documentos', values(event.target)); });
byId('feedback-filters').addEventListener('submit', event => { event.preventDefault(); panel.filter('feedbacks', values(event.target)); });
const analyticsForm = byId('analytics-filters');
analyticsForm.addEventListener('submit', event => { event.preventDefault(); panel.filter('analytics', values(analyticsForm)); });
byId('analytics-period').addEventListener('change', () => {
  const custom = byId('analytics-period').value === 'custom';
  byId('analytics-custom').hidden = !custom;
  for (const field of ['start', 'end']) { analyticsForm.elements[field].disabled = !custom; analyticsForm.elements[field].required = custom; }
  panel.analyticsDraft(values(analyticsForm));
  if (!custom) panel.filter('analytics', values(analyticsForm));
});
byId('analytics-assistant').addEventListener('change', () => {
  panel.analyticsDraft(values(analyticsForm));
  if (analyticsForm.checkValidity()) panel.filter('analytics', values(analyticsForm));
});
for (const field of ['start', 'end']) analyticsForm.elements[field].addEventListener('input', () => panel.analyticsDraft(values(analyticsForm)));
byId('document-create').addEventListener('submit', event => {
  event.preventDefault(); const form = event.target;
  panel.createDocument({name: form.elements.name.value, description: form.elements.description.value, assistant: Number(form.elements.assistant.value)}, form.elements.file.files[0]);
});
byId('document-new').addEventListener('click', () => panel.newDocument());
byId('assistant-selection').addEventListener('change', event => panel.selectAssistant(event.target.value));
byId('assistant-edit').addEventListener('submit', event => {
  event.preventDefault(); const form = event.target, data = values(form);
  data.is_active = form.elements.is_active.checked; data.widget_enabled = form.elements.widget_enabled.checked;
  data.widget_allowed_origins = data.widget_allowed_origins.split(/\r?\n/).filter(origin => origin !== '');
  panel.saveAssistant(data);
});
byId('user-create').addEventListener('submit', event => { event.preventDefault(); panel.createUser(values(event.target)); });
panel.start(section()).catch(() => ui.error('global', 'Não foi possível inicializar o painel. Atualize a página.'));
