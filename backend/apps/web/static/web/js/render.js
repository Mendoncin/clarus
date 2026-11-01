import { hasMore } from "./state.js";

const node = (tag, text, className) => {
  const element = document.createElement(tag);
  if (text != null) element.textContent = text;
  if (className) element.className = className;
  return element;
};
let feedbackView;
export function render(state, { prepend = false } = {}) {
  const sameFeedbackView = feedbackView === state.feedbackUi;
  feedbackView = state.feedbackUi;
  const byId = (id) => document.getElementById(id);
  updateFeedbackAnnouncement(document, state.feedbackAnnouncement);
  const scroll = byId("message-scroll");
  const top = scroll.scrollTop;
  const height = scroll.scrollHeight;
  const nearBottom = height - top - scroll.clientHeight < 90;
  const assistant = state.assistants.find((a) => a.id === state.selectedAssistant);
  const select = byId("assistant");
  const options = state.assistants.map((a) => {
    const option = node("option", `${a.name}${a.is_active ? "" : " — indisponível"}`);
    option.value = String(a.id);
    return option;
  });
  const placeholder = node("option", state.ready ? "Selecione um assistente" : "Carregando…");
  placeholder.value = "";
  select.replaceChildren(placeholder, ...options);
  select.title = assistant?.name ?? "Selecione um assistente";
  select.value = String(state.selectedAssistant ?? "");
  select.disabled = !state.ready || !state.assistants.length;
  byId("assistant-title").textContent = assistant?.name ?? "Como podemos ajudar?";
  byId("assistant-description").textContent = assistant ? (assistant.is_active ? assistant.description ?? "" : "Assistente indisponível. O histórico continua acessível.") : "";
  byId("new-conversation").disabled = !state.ready || !assistant?.is_active;
  byId("question").disabled = !state.ready || !assistant?.is_active || state.loading;
  byId("send").disabled = byId("question").disabled || state.sending || state.loadingOlder;
  byId("composer").setAttribute("aria-busy", String(state.sending));
  byId("messages").setAttribute("aria-busy", String(state.loading));
  byId("account-error").textContent = state.accountError;
  byId("chat-error").textContent = state.error;
  byId("navigation-error").textContent = state.navigationError;
  byId("retry-navigation").hidden = !state.navigationError && !state.accountError && !state.creationUncertain;
  byId("operation-feedback").textContent = state.operationNotice === state.error ? "" : state.operationNotice;
  const recovery = byId("recover-operation");
  recovery.hidden = !state.operationNotice;
  recovery.disabled = state.sending;
  recovery.textContent = state.lastOperation?.conversationId ? "Abrir conversa enviada" : "Recuperar pergunta";
  byId("reload-history").hidden = !state.conversationId || (!state.uncertain && !state.error);
  byId("reload-history").disabled = state.loading || state.sending;
  byId("chat-status").textContent = state.sending ? "Aguardando resposta…" : state.loading ? "Carregando histórico…" : state.answerStatus === "insufficient_context" ? "Não há contexto documental suficiente para esta pergunta." : state.answerStatus === "answered" ? "Resposta recebida." : "";
  const older = byId("older-messages");
  older.hidden = state.olderPage < 1;
  older.disabled = state.loadingOlder || state.loading || state.sending;
  older.textContent = state.loadingOlder ? "Carregando…" : "Carregar anteriores";
  const nav = byId("conversations");
  const entries = state.conversations.map((c) => {
    const date = new Date(c.updated_at);
    const label = `${c.assistant.name} — ${Number.isNaN(date.valueOf()) ? `#${c.id}` : date.toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}`;
    const button = node("button", label, "conversation-link");
    button.type = "button";
    button.dataset.conversationId = String(c.id);
    if (c.id === state.conversationId) button.setAttribute("aria-current", "true");
    return button;
  });
  nav.replaceChildren(...(entries.length ? entries : [node("p", state.navigationLoading ? "Carregando conversas…" : "Nenhuma conversa por aqui ainda.", "muted empty-nav")]));
  byId("more-conversations").hidden = !hasMore(state.conversationCount, state.conversationPage);
  byId("more-conversations").disabled = state.navigationLoading;
  const focused = sameFeedbackView ? captureFeedbackFocus(document) : null;
  const messages = state.messages.map((message) => messageNode(message, false, state.feedbackUi?.[message.id]));
  if (state.pending) messages.push(messageNode(state.pending, true));
  if (!messages.length && !state.loading) {
    const empty = node("div", null, "empty-chat");
    empty.append(node("span", "C", "empty-mark"), node("h2", assistant ? "O que você gostaria de saber?" : "Conhecimento ao seu alcance."), node("p", !state.assistants.length && state.ready ? "Nenhum assistente disponível para sua conta." : "Selecione um assistente e consulte a documentação da sua instituição."));
    messages.push(empty);
  }
  byId("messages").replaceChildren(...messages);
  restoreFeedbackFocus(document, focused);
  if (prepend) scroll.scrollTop = top + scroll.scrollHeight - height;
  else if (nearBottom) scroll.scrollTop = scroll.scrollHeight;
  else scroll.scrollTop = top;
}
export function messageNode(message, pending = false, feedbackUi) {
  const article = node("article", null, `message message-${message.role}${pending ? " pending" : ""}`);
  article.append(node("p", message.role === "user" ? "Você" : "Assistente", "message-role"), node("p", message.content, "message-content"));
  if (pending) article.append(node("p", "Enviando…", "muted"));
  if (message.role === "assistant" && message.sources?.length) {
    const sources = node("section", null, "sources");
    const list = node("ul");
    sources.append(node("h3", "Fontes"), list);
    for (const source of message.sources) list.append(node("li", source.document_name?.trim() || `Documento #${source.document_id}`));
    article.append(sources);
  }
  if (!pending) appendFeedback(document, article, message, feedbackUi);
  return article;
}

function appendFeedback(document, article, message, local = {}, blocked = false) {
  if (message.role !== "assistant" || !Number.isSafeInteger(message.id) || message.id <= 0) return;
  const controls = document.createElement("section"); controls.className = "feedback";
  controls.setAttribute("aria-label", "Avaliar resposta");
  controls.setAttribute("aria-live", "off");
  const button = (action, text) => {
    const item = document.createElement("button"); item.type = "button"; item.textContent = text;
    item.dataset ??= {}; item.dataset.feedbackAction = action; item.dataset.messageId = String(message.id);
    item.id = `feedback-${message.id}-${action}`;
    item.dataset.feedbackMessageId = String(message.id);
    // Keep busy controls focusable; main.js and the controller reject activation.
    item.setAttribute("aria-disabled", String(Boolean(local.saving || blocked)));
    controls.append(item); return item;
  };
  for (const [rating, text] of [["positive", "👍 Útil"], ["negative", "👎 Não útil"]]) {
    button(rating, text).setAttribute("aria-pressed", String(message.feedback?.rating === rating));
  }
  button("comment", "Comentar").setAttribute("aria-expanded", String(Boolean(local.open)));
  if (local.open) {
    const label = document.createElement("label"); label.textContent = "Comentário opcional (até 1000 caracteres)";
    const input = document.createElement("textarea"); input.maxLength = 1000;
    input.dataset ??= {}; input.dataset.feedbackDraft = String(message.id);
    input.dataset.feedbackMessageId = String(message.id); input.id = `feedback-${message.id}-draft`;
    input.value = local.draft ?? message.feedback?.comment ?? ""; input.readOnly = Boolean(local.saving || blocked);
    label.append(input); controls.append(label);
    const save = button("save", local.saving ? "Salvando…" : "Salvar comentário");
    save.disabled = !message.feedback?.rating;
    if (!message.feedback?.rating) {
      const hint = document.createElement("p"); hint.textContent = "Selecione Útil ou Não útil para salvar sua avaliação."; controls.append(hint);
    }
  }
  if (local.saving || local.error) {
    const status = document.createElement("p");
    status.textContent = local.error || "Salvando avaliação…"; controls.append(status);
  }
  article.append(controls);
}
function captureFeedbackFocus(document) {
  const active = document.activeElement;
  const id = active?.dataset?.feedbackMessageId;
  const action = active?.dataset?.feedbackDraft ? "draft" : active?.dataset?.feedbackAction;
  if (!/^[1-9][0-9]*$/.test(id ?? "") || !Number.isSafeInteger(Number(id)) || !["positive", "negative", "comment", "save", "draft"].includes(action)) return null;
  return { element: active, id, action, start: active.selectionStart, end: active.selectionEnd, direction: active.selectionDirection };
}
function restoreFeedbackFocus(document, focused) {
  if (!focused) return;
  // Restore only the control removed by this synchronous render, never a saved
  // async focus target. Respect any focus moved elsewhere by a DOM event handler.
  if (document.activeElement !== document.body && document.activeElement !== focused.element) return;
  const target = [focused.action, "comment", "positive"].map(action => document.getElementById(`feedback-${focused.id}-${action}`)).find(element => element && !element.disabled);
  if (!target) return;
  target.focus({ preventScroll: true });
  if (focused.action === "draft" && target.dataset.feedbackDraft) target.setSelectionRange(focused.start, focused.end, focused.direction);
}
function updateFeedbackAnnouncement(document, text = "") {
  const region = document.getElementById("feedback-status");
  if (region && region.textContent !== text) region.textContent = text;
}
