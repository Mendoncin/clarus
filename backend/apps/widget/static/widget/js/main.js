import { publicId } from "./api.js?v=f06";
import { createApi } from "./api.js?v=f06";
import { credentialStorage } from "./state.js?v=f06";
import { createController } from "./controller.js?v=f06";
import { makeRenderer } from "./render.js?v=f06";
const config = JSON.parse(document.getElementById("widget-config").textContent);
const get = (id) => document.getElementById(id);
const controller = createController({ api: createApi({ publicId: config.public_id }), storage: credentialStorage(config.public_id), render: makeRenderer(document, config), notifyParent: (message) => { if (window.parent !== window) window.parent.postMessage(message, "*"); } });
get("launcher").addEventListener("click", () => { controller.setOpen(true); get("question").focus(); });
get("close").addEventListener("click", () => { controller.setOpen(false); get("launcher").focus(); });
get("question").addEventListener("input", (event) => controller.setDraft(event.target.value));
get("composer").addEventListener("submit", (event) => { event.preventDefault(); void controller.send(); });
get("new").addEventListener("click", () => { controller.newConversation(); get("question").focus(); });
get("refresh").addEventListener("click", () => void controller.refresh());
get("older").addEventListener("click", () => void controller.refresh(true));
document.addEventListener("keydown", (event) => { if (event.key === "Escape" && controller.state.open) { controller.setOpen(false); get("launcher").focus(); } });
void controller.init();

get("messages").addEventListener("input", (event) => {
  const target = event.target;
  if (target.dataset.feedbackDraft) controller.feedbackEditor(publicId(target.dataset.feedbackDraft), target.value);
});
get("messages").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-feedback-action]");
  if (!button || button.getAttribute("aria-disabled") === "true") return;
  const id = publicId(button.dataset.messageId);
  if (button.dataset.feedbackAction === "comment") { controller.feedbackEditor(id); return; }
  const message = controller.state.messages.find((m) => m.id === id);
  const rating = button.dataset.feedbackAction === "save" ? message?.feedback?.rating : button.dataset.feedbackAction;
  void controller.rateMessage(id, rating);
});
