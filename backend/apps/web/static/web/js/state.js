import { publicId } from "./api.js?v=f06";
export function createState() {
  return { assistants: [], selectedAssistant: null, conversationId: null, generation: 0, messages: [], feedbackUi: {}, feedbackAnnouncement: "", pending: null, sending: false, sendTicket: null, loading: false, loadingOlder: false, olderPage: 0, error: "", uncertain: false, answerStatus: null, conversations: [], conversationPage: 0, conversationCount: 0, navigationLoading: false, navigationError: "", ready: false, accountError: "", creationUncertain: false, lastOperation: null, operationNotice: "" };
}
export const lastPage = (count, size = 100) => Math.max(1, Math.ceil(count / size));
export const hasMore = (count, page, size = 20) => page * size < count;
export function mergeMessages(...groups) {
  const unique = new Map();
  for (const message of groups.flat()) if (publicId(message.id)) { unique.delete(message.id); unique.set(message.id, message); }
  return [...unique.values()];
}
export function ticket(state) { return { generation: state.generation, conversationId: state.conversationId }; }
export function isCurrent(state, request) { return state.generation === request.generation && state.conversationId === request.conversationId; }
export function selectView(state, assistantId, conversationId = null) {
  state.generation += 1;
  state.selectedAssistant = assistantId;
  state.conversationId = conversationId;
  state.messages = [];
  state.feedbackUi = {};
  state.feedbackAnnouncement = "";
  state.pending = null;
  state.error = "";
  state.uncertain = false;
  state.answerStatus = null;
  state.creationUncertain = false;
  state.olderPage = 0;
  state.loading = false;
  state.loadingOlder = false;
  state.conversations = [];
  state.conversationPage = 0;
  state.conversationCount = 0;
  state.navigationLoading = false;
  state.navigationError = "";
  return ticket(state);
}
export function beginSend(state, content) {
  const assistant = state.assistants.find((a) => a.id === state.selectedAssistant);
  if (!state.ready || state.sending || state.loading || state.loadingOlder || !assistant?.is_active || typeof content !== "string" || !content.trim() || [...content].length > 4000) return null;
  const request = ticket(state);
  state.sending = true;
  state.sendTicket = request;
  state.creationUncertain = false;
  state.answerStatus = null;
  state.pending = { id: `pending-${state.generation}`, role: "user", content, sources: [] };
  state.error = "";
  state.uncertain = false;
  return request;
}
export function attachConversation(state, request, id) {
  if (!isCurrent(state, request)) return false;
  state.conversationId = id;
  request.conversationId = id;
  return true;
}
export function reconcileTurn(state, request, result) {
  if (!isCurrent(state, request)) return false;
  state.messages = mergeMessages(state.messages, [result.user_message, result.assistant_message]);
  state.pending = null;
  state.answerStatus = result.status;
  return true;
}
export function failSend(state, request, uncertain) {
  if (!isCurrent(state, request)) return false;
  state.pending = null;
  state.uncertain = uncertain;
  return true;
}
export function finishSend(state, request) {
  if (state.sendTicket !== request) return;
  state.sending = false;
  state.sendTicket = null;
  if (isCurrent(state, request)) state.pending = null;
}
export function applyHistory(state, request, messages, page, prepend = false) {
  if (!isCurrent(state, request)) return false;
  state.messages = prepend ? mergeMessages(messages, state.messages) : mergeMessages(messages);
  state.olderPage = page - 1;
  state.pending = null;
  return true;
}
export const isUncertain = (outcome) => ["technical", "network", "timeout", "unexpected"].includes(outcome.kind);
export function errorText(outcome) {
  const texts = { validation: "Confira os dados da pergunta e tente novamente.", authentication: "Sua sessão terminou. Entre novamente.", forbidden: "Sem acesso.", unavailable: "Conversa indisponível.", inactive: "Assistente indisponível.", throttled: "Muitas solicitações. Aguarde antes de tentar novamente.", technical: "Não foi possível concluir a solicitação.", network: "Não foi possível confirmar a solicitação. Verifique sua conexão.", timeout: "O tempo de espera terminou.", unexpected: "Não foi possível confirmar a resposta do servidor." };
  if (outcome.kind === "forbidden" && outcome.unsafe) return "Acesso negado. Se sua sessão foi atualizada, recarregue a página e tente novamente.";
  return (texts[outcome.kind] ?? texts.unexpected) + (outcome.retryAfter != null ? ` Tente em ${outcome.retryAfter} segundos.` : "");
}
export const uncertaintyText = "Sua pergunta pode ter sido registrada sem resposta. Verifique o histórico antes de reenviar.";

export const creationUncertaintyText = "Não foi possível confirmar a criação da conversa. Ela pode ter sido criada. Verifique suas conversas antes de tentar novamente.";
