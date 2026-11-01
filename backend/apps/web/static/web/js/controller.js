import { positiveId } from "./api.js";
import { createState, ticket, isCurrent, selectView, beginSend, attachConversation, reconcileTurn, failSend, finishSend, applyHistory, mergeMessages, lastPage, hasMore, isUncertain, errorText, uncertaintyText, creationUncertaintyText } from "./state.js";

// Browser orchestration, with only HTTP and view effects supplied by main.js.
export function createController({ api, ui, state = createState() }) {
  let bootGeneration = 0;
  let navigationSerial = 0;
  const render = (_state = state, options) => ui.render(state, options);
  const syncUrl = (replace = false) => ui.syncUrl(state.conversationId, replace);
  function authenticationLost(outcome) {
    if (outcome.kind !== "authentication") return false;
    const next = state.conversationId ? `/chat/?conversation=${state.conversationId}` : "/chat/";
    ui.login(next);
    return true;
  }
  function showFailure(outcome, request = ticket(state)) {
    if (!isCurrent(state, request)) return;
    if (authenticationLost(outcome)) return;
    if (outcome.kind === "unavailable") {
      selectView(state, state.selectedAssistant);
      syncUrl(true);
      ui.setDraft("");
    }
    if (outcome.kind === "inactive") {
      const assistant = state.assistants.find((a) => a.id === state.selectedAssistant);
      if (assistant) assistant.is_active = false;
    }
    state.error = errorText(outcome);
  }
  async function loadConversations(reset = false) {
    if (!state.ready || (!reset && state.navigationLoading)) return;
    const request = ticket(state);
    const serial = ++navigationSerial;
    const page = reset ? 1 : state.conversationPage + 1;
    state.navigationLoading = true;
    state.navigationError = "";
    render(state);
    try {
      const result = await api.listConversations(state.selectedAssistant, page);
      if (!isCurrent(state, request) || serial !== navigationSerial) return;
      if (!result.ok) {
        if (!authenticationLost(result)) state.navigationError = errorText(result);
        return;
      }
      const rows = reset ? [] : state.conversations;
      state.conversations = [...new Map([...rows, ...result.data.results].map((c) => [c.id, c])).values()];
      state.conversationCount = result.data.count;
      state.conversationPage = page;
    } finally {
      if (isCurrent(state, request) && serial === navigationSerial) { state.navigationLoading = false; render(state); }
    }
  }
  async function loadHistory(request = ticket(state)) {
    if (!request.conversationId || !isCurrent(state, request)) return false;
    state.loading = true;
    render(state);
    try {
      let result = await api.getMessages(request.conversationId, 1, 100);
      if (!isCurrent(state, request)) return false;
      if (!result.ok) { showFailure(result, request); return false; }
      const page = lastPage(result.data.count);
      const firstPage = result.data.results;
      if (page > 1) result = await api.getMessages(request.conversationId, page, 100);
      if (!isCurrent(state, request)) return false;
      if (!result.ok) { showFailure(result, request); return false; }
      let messages = result.data.results;
      let oldestPage = page;
      if (page > 1 && messages.length < 100) {
        const previous = page === 2 ? { ok: true, data: { results: firstPage } } : await api.getMessages(request.conversationId, page - 1, 100);
        if (!isCurrent(state, request)) return false;
        if (!previous.ok) { showFailure(previous, request); return false; }
        messages = mergeMessages(previous.data.results, messages);
        oldestPage = page - 1;
      }
      applyHistory(state, request, messages, oldestPage);
      return true;
    } finally {
      if (isCurrent(state, request)) { state.loading = false; render(state); }
    }
  }
  async function openConversation(id, updateUrl = true) {
    const known = state.conversations.find((c) => c.id === id);
    const request = selectView(state, known?.assistant.id ?? null, id);
    ui.setDraft("");
    state.loading = true;
    if (updateUrl) syncUrl();
    render(state);
    // The paginated list supplies only metadata. Never fetch the unbounded detail history.
    let conversation = known;
    let page = 1;
    while (!conversation && isCurrent(state, request)) {
      const result = await api.listConversations(null, page, 100);
      if (!isCurrent(state, request)) return;
      if (!result.ok) { state.loading = false; showFailure(result, request); render(state); return; }
      conversation = result.data.results.find((c) => c.id === id);
      if (!conversation && (!hasMore(result.data.count, page, 100) || !result.data.results.length)) break;
      page += 1;
    }
    if (!isCurrent(state, request)) return;
    if (!conversation) { state.loading = false; showFailure({ kind: "unavailable" }, request); render(state); return; }
    state.selectedAssistant = conversation.assistant.id;
    await Promise.all([loadHistory(request), loadConversations(true)]);
  }
  async function restoreLocation() {
    if (!state.ready) return;
    const raw = ui.getConversationParam();
    if (raw !== null) {
      const id = positiveId(raw);
      if (id) { await openConversation(id, false); return; }
      selectView(state, null);
      state.error = "Conversa indisponível.";
      syncUrl(true);
      render(state);
      return;
    }
    const active = state.assistants.filter((a) => a.is_active);
    selectView(state, active.length === 1 ? active[0].id : null);
    ui.setDraft("");
    render(state);
    await loadConversations(true);
  }
  async function boot() {
    const generation = ++bootGeneration;
    state.accountError = "";
    state.navigationError = "";
    render(state);
    const me = await api.getMe();
    if (generation !== bootGeneration) return;
    if (!me.ok) {
      if (!authenticationLost(me)) state.accountError = me.kind === "forbidden" ? "Sua conta não possui uma instituição ativa." : errorText(me);
      render(state);
      return;
    }
    const assistants = [];
    let page = 1;
    while (true) {
      const result = await api.listAssistants(page, 100);
      if (generation !== bootGeneration) return;
      if (!result.ok) { if (!authenticationLost(result)) state.accountError = errorText(result); render(state); return; }
      // Administrative system_prompt is deliberately never copied into product state.
      assistants.push(...result.data.results.map(({ id, name, description, is_active }) => ({ id, name, description, is_active })));
      if (!hasMore(result.data.count, page, 100) || !result.data.results.length) break;
      page += 1;
    }
    state.assistants = assistants;
    state.ready = true;
    await restoreLocation();
  }

  function operationFailure(operation, outcome) {
    operation.outcome = outcome;
    operation.uncertain = isUncertain(outcome);
    operation.phase = operation.conversationId ? "send_failed" : "create_failed";
    const current = isCurrent(state, operation.request);
    if (current) {
      failSend(state, operation.request, operation.uncertain);
      if (!operation.conversationId && operation.uncertain) {
        state.creationUncertain = true;
        state.error = creationUncertaintyText;
      } else showFailure(outcome, operation.request);
    }
    if (!current || (!operation.conversationId && operation.uncertain)) {
      state.operationNotice = operation.conversationId
        ? `Uma pergunta em outra conversa precisa de atenção. ${operation.uncertain ? uncertaintyText : errorText(outcome)}`
        : operation.uncertain ? creationUncertaintyText : `A pergunta não foi enviada. ${errorText(outcome)}`;
    }
    // An expired session is global, but must never redirect to another user's URL input.
    if (!current && outcome.kind === "authentication") authenticationLost(outcome);
  }
  async function recoverUncertainSend(operation, outcome) {
    if (!isCurrent(state, operation.request)) return;
    state.error = `${errorText(outcome)} ${uncertaintyText}`;
    const restored = await loadHistory(operation.request);
    if (isCurrent(state, operation.request)) state.error = `${errorText(outcome)} ${uncertaintyText}${restored ? "" : " Não foi possível recarregar o histórico."}`;
  }
  async function submit(content = ui.getDraft()) {
    const request = beginSend(state, content);
    if (!request) return;
    const operation = {
      context: Object.freeze({ assistantId: state.selectedAssistant, content, originConversationId: request.conversationId, generation: request.generation, identity: Symbol("send") }),
      request, conversationId: request.conversationId,
      phase: request.conversationId ? "sending" : "creating", uncertain: false, outcome: null,
    };
    state.lastOperation = operation;
    state.operationNotice = "";
    render(state);
    try {
      if (!operation.conversationId) {
        const created = await api.createConversation(operation.context.assistantId);
        if (!created.ok) {
          operationFailure(operation, created);
          if (isCurrent(state, request) && operation.uncertain) await loadConversations(true);
          return;
        }
        operation.conversationId = created.data.id;
        // Navigation only invalidates rendering. It does not cancel the authorized send.
        if (attachConversation(state, request, operation.conversationId)) syncUrl(true);
      }
      operation.phase = "sending";
      const result = await api.sendMessage(operation.conversationId, operation.context.content);
      if (result.ok) {
        operation.phase = "answered";
        if (reconcileTurn(state, request, result.data)) {
          if (ui.getDraft() === content) ui.setDraft("");
          await loadConversations(true);
        } else {
          state.operationNotice = "Sua pergunta foi enviada em outra conversa. Você pode abri-la para consultar a resposta.";
          if (state.conversationId === operation.conversationId) await loadHistory(ticket(state));
        }
      } else {
        operationFailure(operation, result);
        if (operation.uncertain) await recoverUncertainSend(operation, result);
      }
    } catch {
      const outcome = { kind: "network", status: 0 };
      operationFailure(operation, outcome);
      if (operation.conversationId) await recoverUncertainSend(operation, outcome);
      else if (isCurrent(state, request)) await loadConversations(true);
    } finally {
      finishSend(state, request);
      render(state);
      if (isCurrent(state, request)) ui.focusDraft();
    }
  }
  async function recoverOperation() {
    const operation = state.lastOperation;
    if (!operation || state.sending) return;
    if (operation.conversationId) {
      const recoveryGeneration = state.generation + 1;
      await openConversation(operation.conversationId);
      // A second navigation or send must remain authoritative, even back to this ID.
      if (state.generation !== recoveryGeneration || state.conversationId !== operation.conversationId || state.lastOperation !== operation || state.sending) return;
      if (operation.phase !== "answered") {
        ui.setDraft(operation.context.content);
        state.error = operation.uncertain ? uncertaintyText : errorText(operation.outcome);
        state.uncertain = operation.uncertain;
      }
    } else {
      selectView(state, operation.context.assistantId);
      ui.setDraft(operation.context.content);
      state.creationUncertain = operation.uncertain;
      state.error = operation.uncertain ? creationUncertaintyText : errorText(operation.outcome);
      syncUrl();
      const recoveryRequest = ticket(state);
      await loadConversations(true);
      if (!isCurrent(state, recoveryRequest) || state.lastOperation !== operation || state.sending) return;
    }
    state.operationNotice = "";
    render(state);
    ui.focusDraft();
  }
  function draft(assistantId = state.selectedAssistant) {
    selectView(state, assistantId);
    ui.setDraft("");
    syncUrl(); render(state);
    return loadConversations(true);
  }
  async function reloadHistory() {
    const request = ticket(state);
    const uncertainty = state.uncertain;
    state.error = "";
    await loadHistory(request);
    if (isCurrent(state, request)) { if (uncertainty) state.error = uncertaintyText; render(state); }
  }
  async function loadOlder() {
    if (!state.olderPage || state.loadingOlder || state.sending) return;
    const request = ticket(state);
    const page = state.olderPage;
    state.loadingOlder = true; render(state);
    try {
      const result = await api.getMessages(request.conversationId, page, 100);
      if (!isCurrent(state, request)) return;
      if (!result.ok) showFailure(result, request);
      else { applyHistory(state, request, result.data.results, page, true); render(state, { prepend: true }); }
    } finally { if (isCurrent(state, request)) { state.loadingOlder = false; render(state); } }
  }
  function feedbackEditor(messageId, draft) {
    const message = state.messages.find((m) => m.id === messageId && m.role === "assistant");
    if (!message || !Number.isSafeInteger(messageId) || messageId <= 0) return;
    const local = state.feedbackUi[messageId] ??= { saving: false, error: null, open: false, draft: message.feedback?.comment ?? "" };
    if (draft !== undefined) { local.draft = draft; return; }
    if (local.saving) return;
    local.open = !local.open;
    render(state);
  }
  async function rateMessage(conversationId, messageId, rating, comment) {
    if (conversationId !== state.conversationId) return;
    const message = state.messages.find((m) => m.id === messageId && m.role === "assistant");
    if (!message || !Number.isSafeInteger(messageId) || messageId <= 0 || !["positive", "negative"].includes(rating)) return;
    const local = state.feedbackUi[messageId] ??= { saving: false, error: null, open: false, draft: message.feedback?.comment ?? "" };
    if (local.saving) return;
    const request = ticket(state);
    local.saving = true; local.error = null; state.feedbackAnnouncement = "Salvando avaliação…"; render(state);
    try {
      const result = await api.rateMessage(conversationId, messageId, rating, comment ?? (local.open ? local.draft : message.feedback?.comment ?? ""));
      if (!isCurrent(state, request)) return;
      if (result.ok) {
        const current = state.messages.find((m) => m.id === messageId);
        if (current) current.feedback = result.data;
        local.draft = result.data.comment;
        state.feedbackAnnouncement = "Avaliação salva.";
      } else if (!authenticationLost(result)) { local.error = feedbackError(result); state.feedbackAnnouncement = local.error; }
    } catch { if (isCurrent(state, request)) { local.error = feedbackError({ kind: "network" }); state.feedbackAnnouncement = local.error; } }
    finally { local.saving = false; if (isCurrent(state, request)) render(state); }
  }
  function feedbackError(result) {
    return "Não foi possível salvar a avaliação." + (result.retryAfter != null ? ` Tente em ${result.retryAfter} segundos.` : " Tente novamente.");
  }
  return { feedbackEditor, rateMessage, state, boot, submit, draft, openConversation, restoreLocation, loadHistory, loadOlder, loadConversations, reloadHistory, recoverOperation };
}
