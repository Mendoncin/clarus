import { createApi, positiveId } from "./api.js";
import { createState, ticket, isCurrent, selectView, beginSend, attachConversation, reconcileTurn, failSend, finishSend, applyHistory, lastPage, hasMore, isUncertain, errorText, uncertaintyText } from "./state.js";
import { render } from "./render.js";

const api = createApi({ csrfToken: document.querySelector('meta[name="csrf-token"]').content });
const state = createState();
const byId = (id) => document.getElementById(id);
let bootGeneration = 0;
let navigationSerial = 0;
function syncUrl(replace = false) {
  const path = state.conversationId ? `/chat/?conversation=${state.conversationId}` : "/chat/";
  window.history[replace ? "replaceState" : "pushState"](null, "", path);
}
function authenticationLost(outcome) {
  if (outcome.kind !== "authentication") return false;
  const next = state.conversationId ? `/chat/?conversation=${state.conversationId}` : "/chat/";
  window.location.assign(`/login/?next=${encodeURIComponent(next)}`);
  return true;
}
function showFailure(outcome, request = ticket(state)) {
  if (!isCurrent(state, request)) return;
  if (authenticationLost(outcome)) return;
  if (outcome.kind === "unavailable") {
    selectView(state, state.selectedAssistant);
    syncUrl(true);
    byId("question").value = "";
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
    if (page > 1) result = await api.getMessages(request.conversationId, page, 100);
    if (!isCurrent(state, request)) return false;
    if (!result.ok) { showFailure(result, request); return false; }
    applyHistory(state, request, result.data.results, page);
    return true;
  } finally {
    if (isCurrent(state, request)) { state.loading = false; render(state); }
  }
}
async function openConversation(id, updateUrl = true) {
  const known = state.conversations.find((c) => c.id === id);
  const request = selectView(state, known?.assistant.id ?? null, id);
  byId("question").value = "";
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
  const raw = new URL(window.location.href).searchParams.get("conversation");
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
  byId("question").value = "";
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
async function submit(event) {
  event.preventDefault();
  const content = byId("question").value;
  const request = beginSend(state, content);
  if (!request) return;
  render(state);
  try {
    if (!request.conversationId) {
      const created = await api.createConversation(state.selectedAssistant);
      if (!isCurrent(state, request)) return;
      if (!created.ok) { failSend(state, request, false); showFailure(created, request); return; }
      attachConversation(state, request, created.data.id);
      syncUrl(true);
    }
    const result = await api.sendMessage(request.conversationId, content);
    if (!isCurrent(state, request)) return;
    if (result.ok) {
      reconcileTurn(state, request, result.data);
      if (byId("question").value === content) byId("question").value = "";
      await loadConversations(true);
    } else {
      const uncertain = isUncertain(result);
      failSend(state, request, uncertain);
      showFailure(result, request);
      if (uncertain && isCurrent(state, request)) {
        state.error = `${errorText(result)} ${uncertaintyText}`;
        const restored = await loadHistory(request);
        if (isCurrent(state, request)) state.error = `${errorText(result)} ${uncertaintyText}${restored ? "" : " Não foi possível recarregar o histórico."}`;
      }
    }
  } catch {
    if (failSend(state, request, true)) {
      state.error = uncertaintyText;
      await loadHistory(request);
      if (isCurrent(state, request)) state.error = uncertaintyText;
    }
  } finally {
    finishSend(state, request);
    render(state);
    if (isCurrent(state, request)) byId("question").focus();
  }
}
byId("composer").addEventListener("submit", submit);
byId("question").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) { event.preventDefault(); byId("composer").requestSubmit(); }
});
byId("assistant").addEventListener("change", () => {
  selectView(state, positiveId(byId("assistant").value));
  byId("question").value = "";
  syncUrl(); render(state); void loadConversations(true);
});
byId("new-conversation").addEventListener("click", () => {
  selectView(state, state.selectedAssistant);
  byId("question").value = "";
  syncUrl(); render(state); void loadConversations(true); byId("question").focus();
});
byId("conversations").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-conversation-id]");
  const id = positiveId(button?.dataset.conversationId);
  if (id) void openConversation(id);
});
byId("more-conversations").addEventListener("click", () => { void loadConversations(); });
byId("retry-navigation").addEventListener("click", () => { if (!state.ready) void boot(); else void loadConversations(true); });
byId("reload-history").addEventListener("click", async () => {
  const request = ticket(state);
  const uncertainty = state.uncertain;
  state.error = "";
  await loadHistory(request);
  if (isCurrent(state, request)) { if (uncertainty) state.error = uncertaintyText; render(state); }
});
byId("older-messages").addEventListener("click", async () => {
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
});
window.addEventListener("popstate", () => { void restoreLocation(); });
// Collapse the native disclosure initially on narrow screens; users can still open it.
if (window.matchMedia("(max-width: 700px)").matches) document.querySelector(".history-panel").open = false;
void boot();
