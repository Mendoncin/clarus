export function foreground(color) {
  const rgb = color.slice(1).match(/../g).map((c) => parseInt(c, 16) / 255).map((v) => v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
  const luminance = rgb[0] * 0.2126 + rgb[1] * 0.7152 + rgb[2] * 0.0722;
  return (luminance + 0.05) / 0.05 >= 1.05 / (luminance + 0.05) ? "#000000" : "#ffffff";
}
export function makeRenderer(document, config) {
  const get = (id) => document.getElementById(id);
  const color = /^#[0-9a-f]{6}$/i.test(config.primary_color) ? config.primary_color : "#245b48";
  document.documentElement.style.setProperty("--widget-primary", color);
  document.documentElement.style.setProperty("--widget-foreground", foreground(color));
  get("name").textContent = config.name;
  get("greeting").textContent = config.greeting || "Olá! Como posso ajudar com as informações da instituição?";
  let signature = "";
  return (state) => {
    get("panel").hidden = !state.open; get("launcher").hidden = state.open;
    get("launcher").setAttribute("aria-expanded", String(state.open));
    get("error").textContent = state.error;
    get("activity").textContent = state.sending ? "Enviando…" : state.loading ? "Carregando…" : "";
    const blocked = state.sending || state.loading || state.ended || state.unavailable || state.creationUncertain;
    get("send").disabled = blocked; get("question").disabled = blocked;
    get("new").disabled = state.sending || state.loading || state.unavailable;
    get("refresh").disabled = state.sending || state.loading || !state.credential || state.unavailable;
    get("older").hidden = !state.olderPage; get("older").disabled = state.loading || state.sending;
    if (get("question").value !== state.draft) get("question").value = state.draft;
    const messages = state.pending ? [...state.messages, state.pending] : state.messages;
    const nextSignature = JSON.stringify([messages, state.feedbackUi, state.ended, state.unavailable]);
    if (signature === nextSignature) return;
    signature = nextSignature;
    const area = get("messages");
    const atBottom = area.scrollHeight - area.scrollTop - area.clientHeight < 60;
    const focused = captureFeedbackFocus(document);
    area.replaceChildren();
    for (const message of messages) {
      const pending = message === state.pending;
      const item = document.createElement("article"); item.className = `message ${message.role}${pending ? " pending" : ""}`;
      const role = document.createElement("strong"); role.textContent = pending ? "Você · envio pendente" : message.role === "user" ? "Você" : config.name;
      const content = document.createElement("p"); content.textContent = message.content;
      item.append(role, content);
      if (message.sources.length) {
        const title = document.createElement("p"); title.textContent = "Fontes:"; item.append(title);
        const sources = document.createElement("ul");
        for (const source of message.sources) { const name = document.createElement("li"); name.textContent = source.document_name; sources.append(name); }
        item.append(sources);
      }
      if (!pending) appendFeedback(document, item, message, state.feedbackUi?.[message.id], state.ended || state.unavailable);
      area.append(item);
    }
    restoreFeedbackFocus(document, focused);
    if (atBottom) area.scrollTop = area.scrollHeight;
  };
}

function appendFeedback(document, article, message, local = {}, blocked = false) {
  if (message.role !== "assistant" || !Number.isSafeInteger(message.id) || message.id <= 0) return;
  const controls = document.createElement("section"); controls.className = "feedback";
  controls.setAttribute("aria-label", "Avaliar resposta");
  const button = (action, text) => {
    const item = document.createElement("button"); item.type = "button"; item.textContent = text;
    item.dataset ??= {}; item.dataset.feedbackAction = action; item.dataset.messageId = String(message.id);
    item.disabled = Boolean(local.saving || blocked); controls.append(item); return item;
  };
  for (const [rating, text] of [["positive", "👍 Útil"], ["negative", "👎 Não útil"]]) {
    button(rating, text).setAttribute("aria-pressed", String(message.feedback?.rating === rating));
  }
  button("comment", "Comentar").setAttribute("aria-expanded", String(Boolean(local.open)));
  if (local.open) {
    const label = document.createElement("label"); label.textContent = "Comentário opcional (até 1000 caracteres)";
    const input = document.createElement("textarea"); input.maxLength = 1000;
    input.dataset ??= {}; input.dataset.feedbackDraft = String(message.id);
    input.value = local.draft ?? message.feedback?.comment ?? ""; input.readOnly = Boolean(local.saving || blocked);
    label.append(input); controls.append(label);
    const save = button("save", local.saving ? "Salvando…" : "Salvar comentário");
    save.disabled ||= !message.feedback?.rating;
    if (!message.feedback?.rating) {
      const hint = document.createElement("p"); hint.textContent = "Selecione Útil ou Não útil para salvar sua avaliação."; controls.append(hint);
    }
  }
  if (local.saving || local.error) {
    const status = document.createElement("p"); status.setAttribute("role", "status");
    status.textContent = local.error || "Salvando avaliação…"; controls.append(status);
  }
  article.append(controls);
}
function captureFeedbackFocus(document) {
  const active = document.activeElement;
  return active?.dataset?.feedbackDraft ? { id: active.dataset.feedbackDraft, start: active.selectionStart, end: active.selectionEnd, direction: active.selectionDirection } : null;
}
function restoreFeedbackFocus(document, focused) {
  if (!focused) return;
  const input = document.querySelector(`textarea[data-feedback-draft="${focused.id}"]`);
  if (input) { input.focus({ preventScroll: true }); input.setSelectionRange(focused.start, focused.end, focused.direction); }
}
