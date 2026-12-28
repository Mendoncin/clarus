# Jobs / asynchronous infrastructure (BK-007)

BK-007 provides Celery 5.6 with Redis as broker and the infrastructure task
`config.tasks.ping`, returning `"pong"` without side effects or database access.
BK-008 adds the first production domain task, `apps.documents.tasks.process_document`.
BK-009 adds the second, `apps.documents.tasks.index_document`.
HTTP `/health/` remains independent of Redis.

## Configuration and worker

Install root `requirements-dev.txt` in the project virtual environment. Settings
use the existing root `.env` convention. Base/development default
`CELERY_BROKER_URL` to `redis://localhost:6379/0`. Production requires a
`rediss://` broker URL with named ACL credentials and a trusted bundle supplied
through `CLARUS_REDIS_CA_FILE`. The broker and cache use separate endpoints and
identities. See the [BK-024 P4 runbook](../bk-024-p4-valkey-celery.md).
Production workers load normal Django settings and need all
existing application configuration (including database, secret and MEDIA_ROOT)
plus the explicit broker URL; there is no separate worker configuration system.

From `backend/`, with the virtual environment activated:

```powershell
# Windows native development; prefork is not supported on Windows.
$env:DJANGO_SETTINGS_MODULE="config.settings.development"
celery -A config worker -l info --pool=solo
```

```sh
# Linux / WSL development
DJANGO_SETTINGS_MODULE=config.settings.development celery -A config worker -l info
# Linux production (with all required environment variables supplied)
DJANGO_SETTINGS_MODULE=config.settings.production celery -A config worker -l info
```

Windows is a development convenience, not an officially supported Celery
platform; use Linux/WSL for deployment. The default settings module is
`config.settings.production`. Select `config.settings.development` explicitly for local workers. Domain tasks are autodiscovered; `CELERY_IMPORTS`
explicitly loads `config.tasks` because config is not an installed domain app.
Worker logging uses the shared BK-022 JSON formatter on stderr, sanitized technical stacks and explicit lifecycle events. Root logging is not hijacked; stdout is not redirected. See [the operational runbook](../bk-022-observability-runbook.md).

## Task and dispatch contract

Future domain tasks live in `apps/<domain>/tasks.py` and use `@shared_task`,
without importing the Celery application. Infrastructure tasks live in
`config/tasks.py`. Accept JSON-serializable primitives only: prefer integer IDs,
strings and booleans; use simple lists/dicts only where needed. Never pass model
instances, QuerySets, requests, uploaded files or Python-only complex objects.
The task serializer and accepted content are JSON only.

A domain job receives an ID, reloads current database state, delegates business
rules to the domain boundary, and explicitly identifies transient failures.
Preferred direction: `Job → domain/service boundary → models/side effects`.
No service layer is introduced before a real operation requires one; jobs should
not accumulate large domain workflows.

For work unrelated to a transaction, `task.delay(...)` is acceptable. Jobs tied
to a database write must publish only after successful commit, normally through
`task.delay_on_commit(...)` or, where more control is needed,
`transaction.on_commit(...)`. `delay_on_commit` does not return a task ID.
A normal/non-robust callback can surface broker publish errors after the business
transaction has already committed; `transaction.on_commit(..., robust=True)`
logs and swallows callback failures after commit. Neither rolls back committed
data or guarantees publication. The first real dispatcher must choose this
trade-off explicitly. BK-008 chooses robust post-commit publication for upload and
manual processing dispatch. Broker publication failure logs Document/File IDs and
can leave a committed pending Document needing admin `/process/` recovery.
Upload reports file creation with HTTP 201 and publication in
`X-Clarus-Task-Publication`. When the post-commit publication fails during a
manual processing request, the API reports HTTP 503 with
`task_publication_unconfirmed`, and the committed Document remains recoverable.
Rollback cancels publication.

## Retry and failure contract

### Redis transport bounds (BK-023 D-16)

The Redis transport uses `socket_connect_timeout=4.0` and `socket_timeout=5.0`.
Four seconds aligns TCP establishment with Celery's existing connection budget;
five seconds covers Kombu 5.6.2's one-second BRPOP plus that four-second margin.
Neither setting is a task time limit. Redis heartbeats are not supported by this
transport. Publisher/task retry counts, backoff, late acknowledgments and the
production visibility timeout are unchanged.

Connection and publication have existing retry layers; these are per-I/O limits,
not a total request SLA. A silent handshake reached the five-second read bound
in the controlled experiment. Commands after connection establishment can enter
producer retries (default three retries with 0/0.2/0.4-second intervals), and
reconnection uses its own existing intervals. Monitor observed latency; do not
derive a universal end-to-end deadline from one socket setting. The systemic
consumer control exercises idle BRPOP, delivery after idle and reconnection.

**Publication timeout does not prove non-delivery.** Redis may commit LPUSH and
lose the reply. A retry can deliver the same logical task more than once; retain
document fencing/idempotency and investigate broker/task identity before manual
recovery. No exactly-once or outbox guarantee exists.

`config.jobs.RETRY_POLICY` supplies exponential backoff, jitter, a 300-second
maximum backoff and `max_retries=3` (at most four attempts including the original).
Each task opts in with an explicit transient exception tuple, for example
`@shared_task(autoretry_for=(SpecificTransientError,), **RETRY_POLICY)`.
The preset deliberately has no `autoretry_for`; no global catch-all retry exists.
Never use `autoretry_for=(Exception,)` or unlimited `max_retries=None`.

Retry only recognized transient failures. Permanent validation/business errors
and unexpected exceptions surface immediately. Exhausted retries retain the
original failure. Do not swallow exceptions or turn failures into successes;
catch only to convert a known transient error to retry or enrich context and
re-raise. Backoff stays well below Redis's usual one-hour visibility timeout;
very long ETA/countdown retries are outside this EPIC.

Final failures remain failures and produce normal worker error logs with
tracebacks. No result backend or persistent result storage exists;
`CELERY_TASK_IGNORE_RESULT=True`. Future product state belongs in domain models.

## Delivery, idempotency and tenant security

### Retry evidence and READY-without-chunks recovery (BK-023 D-17)

Use the structured events together, scoped by trusted institution, document,
generation, processing attempt, task ID and correlation ID:

1. `document.processing`/`document.indexing` with `outcome=retry`,
   `retry_status=requested` means eligibility/intention only. It does **not**
   establish publication. Historical records without the field remain ambiguous.
2. `task.published` with `retry_status=published` confirms that retry publication
   returned successfully at the transport boundary. Its attempt is the *next*
   delivery attempt. `task.retry` follows with the executing attempt and observed
   `task_state=RETRY`; new records say `retry_status=published` only after the
   publish signal. A lost response still permits delivery without confirmation.
3. `task.publish_failed`, `outcome=rejected`, `task_state=REJECTED`,
   `retry_status=publish_failed`, `error_code=publish_failed` reports a proven
   transport failure during Task.retry and the actual postrun rejection.
   `recovery=reindex` applies to indexing, `reprocess` to processing. This event
   does not emit a second task.failed or change Reject(requeue=False).

These are optional closed diagnostic fields within clarus.events/1. Updated
readers accept old records unchanged; old strict readers must be upgraded with
the writer before ingesting the extension. Never reinterpret historical retry
events as publication confirmation. Metrics use existing finite task/outcome
labels; document/task/correlation IDs are **not** metric labels.

To investigate indexing left at READY with processed_text and zero current-model
chunks, first confirm authorized institutional ownership and the current file,
generation and processing_attempt using the existing admin/API and a scoped
read-only query. Correlate the failure with task.published/task.started and the
observed terminal/retry events. On the broker, inspect the exact owned queue and
reserved/unacked task IDs; absence of chunks alone is not proof of message loss.
Do not purge broker state or replay an entire institution indiscriminately.

Do **not** start manual recovery while a legitimate indexing task/retry is queued
or executing, a publication has uncertain outcome, or lifecycle/reset activity
has not been reconciled. Establish a quiescent operational window or coordinate
with the worker operator; logs are observed evidence, not a complete task ledger.
For the proven rejected indexing case, verify READY and preserved processed_text,
then use the existing narrowly selected command:

```sh
python manage.py index_documents --document-id <authorized-document-id>
```

The command takes an ID, not an institution authorization argument: operators
must check the institutional scope before invoking it. It snapshots the current
processing_attempt and calls the existing fenced atomic writer synchronously;
it neither republishes a task nor requires broker availability. If a concurrent
reset supersedes that attempt, an obsolete no-op is legitimate: inspect state
again rather than treating the command's text alone as proof of completion.
Validate current-model chunks, institution/document associations, contiguous
positions, normalized text and absence of duplicate positions; exercise retrieval
through the authorized assistant. Preserve historical message sources. For
processing failure, use the existing authorized `/process/` recovery instead.
There is no new scheduler, automatic reindexing or management command.

`CELERY_TASK_ACKS_LATE=True` acknowledges after execution;
`CELERY_WORKER_PREFETCH_MULTIPLIER=1` reduces unnecessary reservations.
Broker connection retry on startup is enabled. Worker-lost rejection retains
Celery's default, avoiding aggressive poison-message requeue loops.

The practical model is at-least-once execution in retry/redelivery scenarios,
not an exactly-once guarantee. Lost acknowledgements, crashes and retries can
cause duplicates. Late acknowledgements do not guarantee redelivery for every
failure: Celery can still acknowledge tasks on child-process loss by default.

**Every job with side effects must be safe to execute more than once, including
possible concurrent executions.** Future domain services own this property,
using appropriate conditional database transitions, uniqueness constraints,
`get_or_create`, atomic transactions or checks for existing derived artifacts.
No locks or deduplication infrastructure are introduced here.

Workers have no `request.user`. Reload authoritative objects by ID and resolve
tenant ownership through persisted relationships. An arbitrary client-supplied
`institution_id` in a payload never establishes ownership.

BK-008 resolves the BK-005 shared write boundary in `apps.documents.processing`;
see [Documents](documents.md). The thin domain task delegates all lifecycle and
content writes to it, receiving exactly three integers through
`process_document(document_id, document_file_id, processing_generation)`, never
tenant context, models, storage keys or extracted text. It opts into RETRY_POLICY
with autoretry_for=(TransientProcessingError,), explicitly covering transient
storage reads. Intermediate retries leave processing state intact. A retry keeps
its original generation: after a newer /process/ reset it becomes an obsolete
no-op before storage access or claim allocation. Attempts are allocated under the
Document row lock, not passed through Celery. At exhaustion the boundary writes
failed/storage_unavailable only if File, generation, attempt and processing status
still match; the original
exception remains the terminal task failure even if failure marking itself fails.
Known invalid documents are permanent domain outcomes; unexpected bugs are
best-effort marked failed/internal_error and re-raised.

## Automated verification

BK-009 indexing carries two integers: Document ID and the successful processing
attempt. Its thin adapter delegates to `apps.documents.indexing.index_document`.
It uses RETRY_POLICY only for TransientEmbeddingError (provider connection,
timeout, rate limit, 5xx); permanent provider failures and unexpected errors are
not retried. The SDK has retries disabled. Exhaustion leaves the task failed and
Document READY; final indexing state lives in Chunk rows, never Celery results.

Successful processing finalize publishes indexing robustly after commit. Failed
publication logs Document ID/attempt and leaves READY content recoverable through
`python manage.py index_documents`, which calls the domain boundary synchronously
without requiring Redis. Reset removes chunks synchronously in the lifecycle
transaction. Indexing uses READY/attempt fencing and a Document row lock for
atomic delete-and-rebuild; duplicate deliveries may embed twice but cannot leave
mixed or duplicate chunk sets. Existing delivery/idempotency rules remain intact.

From the repository root with the virtual environment activated:

```sh
pytest backend/tests/test_jobs.py
pytest
```

Normal tests use `memory://`, eager execution and eager exception propagation;
test settings remove the development `CELERY_BROKER_URL` environment override
after loading `.env`. Real Redis tests use only `CLARUS_INTEGRATION_BROKER_URL`,
with the ambient development override temporarily removed. These broker
configurations are intentionally separate.
Redis is unnecessary. Retry tests temporarily disable eager propagation to exercise
the full eager retry loop, then explicitly propagate the final failure. The serializer
test disables eager execution while keeping the memory transport.

Integration tests are excluded by default. Use a dedicated disposable Redis
broker/database with no production traffic, then explicitly run:

```powershell
$env:CLARUS_INTEGRATION_BROKER_URL = "redis://localhost:6379/15"
pytest -m integration
```

```sh
CLARUS_INTEGRATION_BROKER_URL=redis://localhost:6379/15 pytest -m integration
```

Absent this variable, the test skips; it never falls back to another broker.
A configured but unavailable broker causes failure. The test uses an isolated
Celery app and unique temporary queue, a framework test worker with `pool="solo"`,
and success/failure signals instead of result-backend reads. Its app/settings
and signal hooks are isolated/restored; it deletes only its own queue.

## Reproducible manual smoke

1. Start a temporary Redis container bound only to localhost (Docker required):

   ```sh
   docker run --rm -d --name clarus-bk007-redis -p 127.0.0.1:6379:6379 redis:7.4.11
   docker exec clarus-bk007-redis redis-cli ping
   ```

   Expect `PONG`. Alternatively use an existing WSL Redis installation. Redis is
   not a Windows-native project dependency. Set `CELERY_BROKER_URL` to this broker
   in the root `.env` or both shells; ensure port 6379 is available first.
2. From `backend/`, start the worker with the Windows solo or Linux/WSL command
   above. Confirm `config.tasks.ping` appears in the startup registered task list.
3. In another activated shell, also from `backend/`, publish:

   ```sh
   python manage.py shell -c "from config.tasks import ping; ping.delay()"
   ```

4. Verify the worker logs receipt and successful execution of `config.tasks.ping`
   returning `pong`. Do not call asynchronous result `.get()`; no backend exists.
5. Stop the worker with Ctrl+C, then stop/remove the temporary Redis container:

   ```sh
   docker stop clarus-bk007-redis
   ```

## Out of scope

OCR, conversational RAG/LLM work, Celery result-backend persistence,
Job/task-status models, Beat,
scheduled jobs, dashboards/Flower, queue priorities/routing, autoscaling,
locks/leases, Docker Compose/containerization, CI and broker health endpoints.

References: [Celery Django integration](https://docs.celeryq.dev/en/stable/django/first-steps-with-django.html),
[task semantics](https://docs.celeryq.dev/en/stable/userguide/tasks.html),
[testing](https://docs.celeryq.dev/en/stable/userguide/testing.html),
[official Redis image](https://hub.docker.com/_/redis).
