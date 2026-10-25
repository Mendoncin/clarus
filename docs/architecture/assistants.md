# Assistants

Assistant is persisted configuration owned directly by one Institution, not an AI
runtime. Its minimum configuration is identity, ownership, name, description,
active state and system prompt. Names may repeat within and across institutions.
`system_prompt` may be empty or multiline, including for active Assistants.
It is stored and edited without execution or provider-specific validation.
As technical configuration, its whitespace round-trips faithfully through the
API, including leading/trailing spaces, indentation and line breaks. Normal name
trimming remains enabled.

`is_active` represents operational state, not deletion. An inactive Assistant
still exists but is non-operational. Its configuration remains visible and
editable; future runtime must respect inactive Assistants. Deactivation is
reversible through PATCH. DELETE physically removes an Assistant. Provider, model,
runtime parameters and other AI integration settings are intentionally absent.

Hard deletion is currently permitted in the product API and internal Django
Admin when retention rules permit. BK-005 Documents reference Assistant with
PROTECT: an Assistant with Documents cannot be deleted, and its API returns 409
Conflict instead of 500. Both Assistant and Documents remain intact. It becomes
deletable again when no protected Documents remain, unless future retention rules
change that behavior. Deactivation remains operational state, never soft delete.
Future Conversations and other knowledge/history resources referencing
Assistant must deliberately define retention and deletion semantics. An accidental
`ForeignKey(Assistant, on_delete=CASCADE)` must not silently erase institutional
history when an Assistant is deleted. Each future domain must choose an appropriate
policy, such as PROTECT, retention or archival; PROTECT is not universally mandated.

The product API uses token authentication and active institutional context.
Members can list and retrieve; institutional admins can also create, patch and
delete. Querysets enforce tenant isolation before lookup; permissions enforce
roles before object lookup. Foreign resource IDs resolve as 404 for authorized
operations. PUT is unsupported.

Ownership comes exclusively from `request.user.institution`. The serializer omits
institution; supplied ownership fields are ignored on create and patch. Assistant
never changes Institution through the product API. Internal Django Admin is
global, permits choosing Institution on creation, and makes it read-only afterward.

There are no public/widget endpoints. Any future public/widget API must not expose
`system_prompt` without an explicit architectural decision.
