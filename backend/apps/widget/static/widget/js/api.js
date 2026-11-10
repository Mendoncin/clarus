export const publicId = (value) => typeof value === "string" && /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(value) ? value : null;
const validFeedback = (data) => data && ["positive", "negative"].includes(data.rating) && typeof data.comment === "string" && typeof data.created_at === "string" && typeof data.updated_at === "string";
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export const validToken = (token) => typeof token === "string" && /^[A-Za-z0-9_-]{43}$/.test(token);
export const validCredential = (data, now = Date.now()) => data && validToken(data.token) && Number.isFinite(Date.parse(data.expires_at)) && Date.parse(data.expires_at) > now;
const message = (m) => m && publicId(m.id) && ["user", "assistant"].includes(m.role) && typeof m.content === "string" && typeof m.created_at === "string" && Array.isArray(m.sources) && m.sources.every((s) => s && typeof s.document_name === "string" && Object.keys(s).length === 1);
const failure = (kind, status = 0, retryAfter = null) => ({ ok: false, kind, status, retryAfter });
export function parseRetryAfter(value, now = Date.now()) {
  if (!value) return null;
  if (/^\d+$/.test(value)) return Number(value);
  const time = Date.parse(value);
  return Number.isFinite(time) ? Math.max(0, Math.ceil((time - now) / 1000)) : null;
}
export function createApi({ publicId: assistantPublicId, fetchImpl = globalThis.fetch, timeoutMs = 120000, setTimer = setTimeout, clearTimer = clearTimeout } = {}) {
  if (typeof assistantPublicId !== "string" || !uuid.test(assistantPublicId)) throw new TypeError("Invalid public identifier");
  const base = `/api/widget/${assistantPublicId}/`;
  async function request(path, { token, body, valid, method = body === undefined ? "GET" : "POST" }) {
    if (token !== undefined && !validToken(token)) return failure("authentication", 401);
    const controller = new AbortController();
    let timedOut = false;
    const timer = setTimer(() => { timedOut = true; controller.abort(); }, timeoutMs);
    try {
      const headers = { Accept: "application/json" };
      if (token) headers.Authorization = `Widget ${token}`;
      if (body !== undefined) headers["Content-Type"] = "application/json";
      const response = await fetchImpl(base + path, { method, credentials: "omit", cache: "no-store", redirect: "error", headers, signal: controller.signal, ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
      let data;
      try { data = await response.json(); } catch { data = null; }
      if (timedOut) return failure("timeout");
      if (!response.ok) return failure(({400: "validation", 401: "authentication", 404: "unavailable", 429: "throttled"})[response.status] ?? (response.status >= 500 ? "technical" : "unexpected"), response.status, parseRetryAfter(response.headers.get("Retry-After")));
      return valid(data) ? { ok: true, data } : failure("unexpected", response.status);
    } catch { return failure(timedOut ? "timeout" : "network"); }
    finally { clearTimer(timer); }
  }
  return {
    createSession: () => request("sessions/", { body: {}, valid: validCredential }),
    getMessages: (token, page = 1) => request(`messages/?page=${Number.isSafeInteger(page) && page > 0 ? page : 1}&page_size=100`, { token, valid: (d) => d && Number.isSafeInteger(d.count) && d.count >= 0 && Array.isArray(d.results) && d.results.every(message) }),
    rateMessage: (token, messageId, rating, comment = "") => {
      if (!publicId(messageId)) throw new TypeError("Invalid Message ID");
      return request(`messages/${messageId}/feedback/`, { token, method: "PUT", body: { rating, comment }, valid: validFeedback });
    },
    sendMessage: (token, content) => request("messages/", { token, body: { content }, valid: (d) => d && ["answered", "insufficient_context"].includes(d.status) && message(d.user_message) && d.user_message.role === "user" && message(d.assistant_message) && d.assistant_message.role === "assistant" }),
  };
}
