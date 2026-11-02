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
deletable again when no protected references remain, unless future retention rules
change that behavior. Deactivation remains operational state, never soft delete.
BK-012 Conversation references Assistant with PROTECT: retained conversation
history blocks Assistant deletion and the existing API handler returns 409, even
when no Documents remain. Deactivation leaves history readable but prevents new
Conversations and turns. Other knowledge/history resources referencing
Assistant must deliberately define retention and deletion semantics. An accidental
`ForeignKey(Assistant, on_delete=CASCADE)` must not silently erase institutional
history when an Assistant is deleted. Each future domain must choose an appropriate
policy, such as PROTECT, retention or archival; PROTECT is not universally mandated.

The product API uses token authentication and active institutional context.
Members can list and retrieve; institutional admins can also create, patch and
delete. Querysets enforce tenant isolation before lookup; permissions enforce
roles before object lookup. Foreign resource IDs resolve as 404 for authorized
operations. PUT is unsupported.

BK-018 deliberately narrows the read contract: members receive only `id`,
`public_id`, `name`, `description`, `is_active`, `created_at`, `updated_at`.
Institutional admins retain `system_prompt` and all Widget configuration fields.
This is potentially breaking for clients relying on the former member exposure.
Use an appropriately authorized admin account or an approved integration surface;
do not promote members merely to work around field restrictions. Chat selection,
nested Conversation Assistant metadata, public Widget configuration and
IntegrationSession contracts remain unchanged. Unpublished Widgets are normal
opt-in configuration and do not create operational warnings.

Ownership comes exclusively from `request.user.institution`. The serializer omits
institution; supplied ownership fields are ignored on create and patch. Assistant
never changes Institution through the product API. Internal Django Admin is
global, permits choosing Institution on creation, and makes it read-only afterward.

## Public Widget configuration (BK-015)

Assistant additionally has an immutable server-generated unique `public_id` UUID,
`widget_enabled=False`, `widget_allowed_origins=[]` (PostgreSQL ArrayField), optional
`widget_primary_color` (#RRGGBB) and `widget_greeting` (plain text, max 500).
Institutional admins configure these through the existing scoped API; members
remain read-only. Internal Django Admin shares origin/color validation. Publication
is explicitly opt-in and requires an active Assistant and active Institution on
every public request. Missing/unpublished/inactive states share a safe 404.
The allowlist accepts at most ten exact normalized HTTPS origins, no wildcards;
empty denies framing. Development HTTP loopback requires a dedicated opt-in.
The staged migration backfills a different UUID for each existing row before
requiring non-null/unique, preserving internal PKs and all existing data.

The public iframe exposes only UUID, name, greeting and color. Public message
sources expose Document names only; publishing can disclose these names. Prompts,
private descriptions, provider settings, IDs and file downloads are not exposed.
See [Widget integration and operations](../widget.md).

## Generation (BK-010)

`apps.assistants.generation.generate_text` is the synchronous internal generation
boundary. It consumes an already authorized Assistant instance, including unsaved
instances, without database access. Runtime fields (`is_active`, `system_prompt`)
must already be loaded; deferred runtime fields are rejected with ValueError.

Receiving a valid Assistant instance is not itself authorization. The caller must
obtain the Assistant through trusted tenant-scoped/authenticated context before
calling generation. The boundary does not implement tenant authorization.
Inactive Assistants cannot generate.

Nonblank `system_prompt` is sent literally through Responses `instructions`,
preserving all whitespace. Blank prompts omit Assistant instructions. The prompt is never
exposed by this boundary, and no default prompt or context is injected. Input must
be a nonblank string and is also preserved literally, without truncation.

The optional keyword-only `platform_instructions: str | None` and
`platform_reminder: str | None` accept generic application-controlled rules, not
Assistant/provider configuration fields. Non-string values raise ValueError before
client construction; None and whitespace-only strings are absent. Present sections
are composed in order: platform instructions, literal Assistant system prompt,
platform reminder, separated by exactly two newlines. All nonblank strings preserve
their original contents. If none are present, `instructions` is omitted.
This ordering expresses application intent, not an absolute instruction-following
guarantee. Generation remains unaware of Documents, retrieval and RAG.

The provider is synchronous OpenAI Responses, using the existing OPENAI_API_KEY.
Code-level settings select GPT-6 Luna (`gpt-6-luna`), a 60-second timeout, and a 1024-token
output ceiling. There are no environment overrides or per-Assistant provider/model
settings. Only temperature (finite 0..2, omitted by default) and max output tokens
(integer 1..ceiling, defaulting to the ceiling) are caller configurable. No arbitrary
provider parameters pass through. Configuration and arguments are validated before
client construction.

For `gpt-6-luna`, Clarus explicitly requests `reasoning={"effort": "none"}` to
preserve optional temperature support. This is an internal runtime decision;
BK-010/BK-011 callers cannot override the model or reasoning effort.

Every request explicitly sends `store=False`. This requests that Responses are not
stored through the provider's normal response-storage mechanism; it is not a
general data-residency or zero-retention guarantee. OpenAI receives system prompts
and generation input. SDK retries are disabled, and the service does not retry.
Transient failures are classified for a future caller to decide whether to retry.
Provider messages/bodies, keys, prompts, input and output are not logged or exposed
in domain errors. Sanitized warnings carry operational identifiers and stable codes.

Frozen GenerationResult returns completed, nonblank text, the provider-reported
model, and optional frozen GenerationUsage (input_tokens, output_tokens,
total_tokens). Missing or malformed usage becomes None; malformed usage logs a
sanitized warning without failing valid text. Incomplete output is rejected.
BK-010 itself does not persist usage or responses. BK-012 persists the RAG answer
through its conversation service; usage and model metadata remain unpersisted.

BK-010 adds no public API and performs no retrieval, chunk search, RAG composition,
conversations, message persistence, streaming or tools. It has no documents-layer
dependency and does not change Assistant models or migrations.
