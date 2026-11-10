import { validCredential, publicId } from "./api.js?v=f06";
export function mergeMessages(...groups) {
  const messages = new Map();
  for (const message of groups.flat()) if (publicId(message.id)) { messages.delete(message.id); messages.set(message.id, message); }
  return [...messages.values()];
}
export const isUncertain = (result) => ["network", "timeout", "technical", "unexpected"].includes(result.kind);
export function credentialStorage(publicId, getStorage = () => globalThis.localStorage) {
  const key = `clarus-widget:${publicId}`;
  let memory = null;
  return {
    read() { try { memory = JSON.parse(getStorage().getItem(key)) ?? memory; } catch { /* memory fallback */ } return memory; },
    write(value) { memory = value; try { getStorage().setItem(key, JSON.stringify(value)); } catch { /* memory fallback */ } },
    clear() { memory = null; try { getStorage().removeItem(key); } catch { /* memory fallback */ } },
  };
}
export function createState() {
  return { open: false, credential: null, messages: [], feedbackUi: {}, feedbackAnnouncement: "", pending: null, draft: "", sending: false, loading: false, error: "", ended: false, unavailable: false, creationUncertain: false, olderPage: 0 };
}
export { validCredential, publicId };
