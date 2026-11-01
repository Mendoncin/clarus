import { createState, validCredential, mergeMessages, isUncertain } from "./state.js";
const errors = { authentication: "Sua sessão terminou. Selecione Nova conversa para continuar.", unavailable: "Assistente indisponível.", validation: "Digite uma pergunta de até 4000 caracteres.", throttled: "Muitas solicitações. Aguarde antes de tentar novamente.", network: "Não foi possível confirmar a solicitação.", timeout: "O tempo de espera terminou.", technical: "Não foi possível concluir a solicitação.", unexpected: "Não foi possível confirmar a resposta do servidor." };
export function createController({ api, storage, render = () => {}, now = Date.now, notifyParent = () => {} }) {
  const state = createState();
  let pendingSequence = 0;
  const show = () => render(state);
  function clearSession() { storage.clear(); state.credential = null; state.ended = true; }
  function fail(result) {
    state.error = (errors[result.kind] ?? errors.unexpected) + (result.retryAfter != null ? ` Tente em ${result.retryAfter} segundos.` : "");
    if (result.kind === "authentication") clearSession();
    if (result.kind === "unavailable") state.unavailable = true;
  }
  function currentCredential() {
    if (validCredential(state.credential, now())) return true;
    clearSession(); fail({ kind: "authentication" }); return false;
  }
  async function history(older = false) {
    if (!currentCredential()) return false;
    const token = state.credential.token;
    let page = older ? state.olderPage : 1;
    let result = await api.getMessages(token, page);
    if (!result.ok) { fail(result); return false; }
    if (!older) {
      page = Math.max(1, Math.ceil(result.data.count / 100));
      if (page > 1) result = await api.getMessages(token, page);
      if (!result.ok) { fail(result); return false; }
    }
    state.messages = mergeMessages(state.messages, result.data.results);
    state.olderPage = page - 1;
    return true;
  }
  return {
    state,
    async init() {
      const stored = storage.read();
      if (stored) {
        state.credential = stored;
        if (currentCredential()) { state.loading = true; show(); await history(); state.loading = false; }
      }
      show();
    },
    setOpen(open) { state.open = Boolean(open); show(); notifyParent({ source: "clarus-widget", type: "resize", state: state.open ? "open" : "closed" }); },
    feedbackEditor(messageId, draft) {
      const message = state.messages.find((m) => m.id === messageId && m.role === "assistant");
      if (!message || !Number.isSafeInteger(messageId) || messageId <= 0) return;
      const local = state.feedbackUi[messageId] ??= { saving: false, error: null, open: false, draft: message.feedback?.comment ?? "" };
      if (draft !== undefined) { local.draft = draft; return; }
      if (local.saving) return;
      local.open = !local.open; show();
    },
    async rateMessage(messageId, rating, comment) {
      const message = state.messages.find((m) => m.id === messageId && m.role === "assistant");
      if (!message || !Number.isSafeInteger(messageId) || messageId <= 0 || !["positive", "negative"].includes(rating)) return;
      const local = state.feedbackUi[messageId] ??= { saving: false, error: null, open: false, draft: message.feedback?.comment ?? "" };
      if (local.saving || state.ended || state.unavailable) return;
      if (!currentCredential()) { show(); return; }
      const token = state.credential.token;
      const view = state.feedbackUi;
      const current = () => state.feedbackUi === view && state.credential?.token === token;
      local.saving = true; local.error = null; state.feedbackAnnouncement = "Salvando avaliação…"; show();
      try {
        const result = await api.rateMessage(token, messageId, rating, comment ?? (local.open ? local.draft : message.feedback?.comment ?? ""));
        if (!current()) return;
        if (result.ok) {
          const target = state.messages.find((m) => m.id === messageId);
          if (target) target.feedback = result.data;
          local.draft = result.data.comment;
          state.feedbackAnnouncement = "Avaliação salva.";
        } else if (result.kind === "authentication") { clearSession(); state.error = errors.authentication; state.feedbackAnnouncement = ""; }
        else { local.error = "Não foi possível salvar a avaliação." + (result.retryAfter != null ? ` Tente em ${result.retryAfter} segundos.` : " Tente novamente."); state.feedbackAnnouncement = local.error; }
      } catch { if (current()) { local.error = "Não foi possível salvar a avaliação. Verifique sua conexão."; state.feedbackAnnouncement = local.error; } }
      finally { local.saving = false; if (state.feedbackUi === view) show(); }
    },
    setDraft(value) { state.draft = value; },
    newConversation() {
      if (state.sending || state.loading || state.unavailable) return;
      storage.clear(); state.credential = null; state.messages = []; state.feedbackUi = {}; state.feedbackAnnouncement = ""; state.pending = null; state.ended = false;
      state.creationUncertain = false; state.error = ""; state.olderPage = 0; show();
    },
    async refresh(older = false) {
      if (state.sending || state.loading || !state.credential || (older && !state.olderPage)) return;
      state.loading = true; show(); await history(older); state.loading = false; show();
    },
    async send(content = state.draft) {
      if (state.sending || state.loading || state.ended || state.unavailable || state.creationUncertain) return;
      if (typeof content !== "string" || !content.trim() || [...content].length > 4000) { fail({kind: "validation"}); show(); return; }
      state.draft = content; state.sending = true; state.error = "";
      state.pending = { id: `pending-${++pendingSequence}`, role: "user", content, sources: [] };
      show();
      try {
        if (state.credential && !currentCredential()) return;
        if (!state.credential) {
          const created = await api.createSession();
          if (!created.ok) {
            fail(created);
            if (isUncertain(created)) { state.creationUncertain = true; state.error += " A conversa pode ter sido criada sem confirmação. Sua pergunta foi preservada. Selecione Nova conversa antes de tentar novamente."; }
            return;
          }
          if (!validCredential(created.data, now())) { state.creationUncertain = true; state.error = "Não foi possível confirmar a sessão. Sua pergunta foi preservada. Selecione Nova conversa."; return; }
          state.credential = created.data; storage.write(created.data);
        }
        if (!currentCredential()) return;
        const result = await api.sendMessage(state.credential.token, content);
        state.pending = null;
        if (result.ok) {
          state.messages = mergeMessages(state.messages, [result.data.user_message, result.data.assistant_message]);
          state.draft = "";
        } else {
          fail(result);
          if (isUncertain(result)) {
            const notice = " Sua pergunta pode ter sido registrada sem resposta. Confira o histórico antes de reenviar. O texto foi preservado.";
            state.error += notice;
            const previous = state.error;
            show();
            if (state.credential) { const loaded = await history(); state.error = loaded ? previous : state.error + notice; }
          }
        }
      } finally { state.pending = null; state.sending = false; show(); }
    },
  };
}
