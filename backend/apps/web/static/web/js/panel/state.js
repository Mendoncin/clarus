export const sections = ['visao-geral', 'documentos', 'assistentes', 'usuarios', 'feedbacks'];
export function createPanelState() {
  return {section: 'visao-geral', me: null, assistants: [], selectedAssistant: null,
    filters: {documentos: {page: 1, status: '', assistant: ''}, usuarios: {page: 1}, feedbacks: {page: 1, rating: '', assistant: ''}},
    pages: {}, summary: null, versions: {}, busy: new Set(), createdDocument: null};
}
