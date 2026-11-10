export const publicId = (value) => typeof value === "string" && /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(value) ? value : null;
const validFeedback = (data) => data && ["positive", "negative"].includes(data.rating) && typeof data.comment === "string" && typeof data.created_at === "string" && typeof data.updated_at === "string";
// Same-origin browser boundary. No token credentials are read or persisted.
export const positiveId = (value) => /^\d+$/.test(String(value)) && Number.isSafeInteger(Number(value)) && Number(value) > 0 ? Number(value) : null;
const pageNumber = (value) => positiveId(value) ?? 1;
const pageSize = (value) => Math.min(100, pageNumber(value));
const validId = (value) => Number.isSafeInteger(value) && value > 0;
const isMessage = (m) => m && publicId(m.id) && ["user", "assistant"].includes(m.role) && typeof m.content === "string" && Array.isArray(m.sources) && m.sources.every((s) => validId(s.document_id) && (s.document_name == null || typeof s.document_name === "string"));
const isConversation = (c) => c && publicId(c.id) && c.assistant && validId(c.assistant.id) && typeof c.assistant.name === "string";
const isAssistant = (a) => a && validId(a.id) && typeof a.name === "string" && typeof a.is_active === "boolean";
const isPage = (test) => (data) => data && Number.isSafeInteger(data.count) && data.count >= 0 && Array.isArray(data.results) && data.results.every(test);
const failure = (kind, status = 0, code = null, retryAfter = null) => ({ ok: false, kind, status, code, retryAfter });
export function parseRetryAfter(value, now = Date.now()) {
  if (!value) return null;
  if (/^\d+$/.test(value)) return Number(value);
  const timestamp = Date.parse(value);
  return Number.isFinite(timestamp) ? Math.max(0, Math.ceil((timestamp - now) / 1000)) : null;
}
export function createApi({ fetchImpl = globalThis.fetch, csrfToken = "", timeoutMs = 120000, setTimer = setTimeout, clearTimer = clearTimeout } = {}) {
  async function request(path, { method = "GET", body, valid = () => true } = {}) {
    const controller = new AbortController();
    let timedOut = false;
    const timer = setTimer(() => { timedOut = true; controller.abort(); }, timeoutMs);
    try {
      const headers = { Accept: "application/json" };
      if (method !== "GET") {
        headers["Content-Type"] = "application/json";
        headers["X-CSRFToken"] = csrfToken;
      }
      const response = await fetchImpl(path, { method, credentials: "same-origin", headers, signal: controller.signal, ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
      let data;
      try { data = await response.json(); } catch { data = null; }
      if (timedOut) return failure("timeout");
      if (!response.ok) {
        const kinds = { 400: "validation", 401: "authentication", 403: "forbidden", 404: "unavailable", 409: "inactive", 429: "throttled" };
        const kind = kinds[response.status] ?? (response.status >= 500 ? "technical" : "unexpected");
        // Only stable codes required by this UI are retained, never raw server detail.
        const code = ["assistant_inactive", "retrieval_unavailable", "generation_unavailable", "generation_failed"].includes(data?.code) ? data.code : null;
        const outcome = failure(kind, response.status, code, parseRetryAfter(response.headers.get("Retry-After")));
        if (response.status === 403 && method !== "GET") outcome.unsafe = true;
        return outcome;
      }
      return valid(data) ? { ok: true, data } : failure("unexpected", response.status);
    } catch {
      return failure(timedOut ? "timeout" : "network");
    } finally { clearTimer(timer); }
  }
  const idPath = (id) => { const value = positiveId(id); if (!value) throw new TypeError("Invalid resource ID"); return value; };
  const uuidPath = (id) => { const value = publicId(id); if (!value) throw new TypeError("Invalid public ID"); return value; };
  const query = (page, size) => `page=${pageNumber(page)}&page_size=${pageSize(size)}`;
  return {
    getMe: () => request("/api/me/", { valid: (data) => data && validId(data.id) && data.institution && validId(data.institution.id) }),
    listAssistants: (page = 1, size = 100) => request(`/api/assistants/?${query(page, size)}`, { valid: isPage(isAssistant) }),
    listConversations: (assistantId = null, page = 1, size = 20) => request(`/api/conversations/?${query(page, size)}${assistantId == null ? "" : `&assistant=${idPath(assistantId)}`}`, { valid: isPage(isConversation) }),
    createConversation: (assistantId) => request("/api/conversations/", { method: "POST", body: { assistant: idPath(assistantId) }, valid: isConversation }),
    getMessages: (id, page = 1, size = 100) => request(`/api/conversations/${uuidPath(id)}/messages/?${query(page, size)}`, { valid: isPage(isMessage) }),
    rateMessage: (id, messageId, rating, comment = "") => request(`/api/conversations/${uuidPath(id)}/messages/${uuidPath(messageId)}/feedback/`, { method: "PUT", body: { rating, comment }, valid: validFeedback }),
    sendMessage: (id, content) => request(`/api/conversations/${uuidPath(id)}/messages/`, { method: "POST", body: { content }, valid: (data) => data && ["answered", "insufficient_context"].includes(data.status) && isMessage(data.user_message) && data.user_message.role === "user" && isMessage(data.assistant_message) && data.assistant_message.role === "assistant" }),
  };
}
