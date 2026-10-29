import { createApi, positiveId } from "./api.js";
import { createController } from "./controller.js";
import { render } from "./render.js";

const byId = (id) => document.getElementById(id);
const api = createApi({ csrfToken: document.querySelector('meta[name="csrf-token"]').content });
const controller = createController({ api, ui: {
  render,
  getDraft: () => byId("question").value,
  setDraft: (value) => { byId("question").value = value; },
  focusDraft: () => byId("question").focus(),
  getConversationParam: () => new URL(window.location.href).searchParams.get("conversation"),
  syncUrl: (id, replace) => window.history[replace ? "replaceState" : "pushState"](null, "", id ? `/chat/?conversation=${id}` : "/chat/"),
  login: (next) => window.location.assign(`/login/?next=${encodeURIComponent(next)}`),
} });
byId("composer").addEventListener("submit", (event) => { event.preventDefault(); void controller.submit(); });
byId("question").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) { event.preventDefault(); byId("composer").requestSubmit(); }
});
byId("assistant").addEventListener("change", () => { void controller.draft(positiveId(byId("assistant").value)); });
byId("new-conversation").addEventListener("click", () => { void controller.draft(); byId("question").focus(); });
byId("conversations").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-conversation-id]");
  const id = positiveId(button?.dataset.conversationId);
  if (id) void controller.openConversation(id);
});
byId("more-conversations").addEventListener("click", () => { void controller.loadConversations(); });
byId("retry-navigation").addEventListener("click", () => { if (!controller.state.ready) void controller.boot(); else void controller.loadConversations(true); });
byId("reload-history").addEventListener("click", () => { void controller.reloadHistory(); });
byId("recover-operation").addEventListener("click", () => { void controller.recoverOperation(); });
byId("older-messages").addEventListener("click", () => { void controller.loadOlder(); });
window.addEventListener("popstate", () => { void controller.restoreLocation(); });
if (window.matchMedia("(max-width: 700px)").matches) document.querySelector(".history-panel").open = false;
void controller.boot();
