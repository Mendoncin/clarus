# Clarus

Clarus provides institutional Assistants and personal Conversation history.
The browser Chat uses Django Templates, plain JavaScript modules and project CSS;
there is no frontend build or npm dependency.

## Local use

Use Python compatible with the pinned requirements. Create/activate a virtual
environment, install `pip install -r requirements-dev.txt`, copy `.env.example`
to `.env`, and configure PostgreSQL with pgvector available on the server. Then:

```bash
python backend/manage.py migrate
python backend/manage.py runserver
```

Use an existing active institutional User (create the Institution, User and
Assistant through the established operational/API workflow). Open
http://127.0.0.1:8000/login/ and then http://127.0.0.1:8000/chat/.
The runserver staticfiles integration serves CSS/JS directly.

## Local Docker runtime (BK-024)

Use Docker with Compose from the repository root. PostgreSQL, Redis and the
worker run on an internal Docker network. The API joins that network and
publishes its port on host loopback. The API and worker share a development
media volume and use a deterministic local provider. `--env-file /dev/null`
keeps the project's real `.env` out of the run.

```bash
export CLARUS_VCS_REF="$(git rev-parse HEAD)"
if [ -n "$(git status --porcelain)" ]; then
    export CLARUS_VCS_REF="${CLARUS_VCS_REF}-dirty"
fi
docker compose --env-file /dev/null build api
docker compose --env-file /dev/null up -d --wait postgres redis
docker compose --env-file /dev/null run --rm migrate
docker compose --env-file /dev/null run --rm grants
docker compose --env-file /dev/null up --no-build -d --wait api worker
curl --fail http://localhost:8000/health/
docker compose --env-file /dev/null exec -T api python manage.py readiness
docker compose --env-file /dev/null exec -T api python - < deploy/smoke.py
```

On an installation with only the legacy Docker builder, build the same image
with `DOCKER_BUILDKIT=0 docker build --build-arg VCS_REF="$CLARUS_VCS_REF"
-t clarus:bk024-local .` before starting Compose.

Compose bootstraps PostgreSQL as `clarus_admin`. Run `migrate` and then
`grants` explicitly as shown above. Both use `clarus_owner` and belong to the
`ops` profile, which Compose enables for a directly targeted service.
`up api worker` starts the runtime as `clarus_app` with PostgreSQL and Redis.
On a new volume, `/health/` can report liveness before the schema is ready.
The readiness command exits with an error and reports
`migrations: pending_migrations`. Apply migrations and grants before sending
work to the API or worker. See the
[PostgreSQL roles runbook](docs/bk-024-p1-postgres.md) for updates, verification,
and backup and recovery of a Phase 1 volume.

Set `CLARUS_LOCAL_PORT` to change the published host port. `docker compose
--env-file /dev/null down` stops the project. The smoke runs readiness before
creating synthetic data in the Compose volumes.

The default image command runs Gunicorn with `config.wsgi:application`.
`GUNICORN_PORT`, `GUNICORN_WORKERS`, `GUNICORN_TIMEOUT`,
`GUNICORN_GRACEFUL_TIMEOUT` and `GUNICORN_LOG_LEVEL` configure it. The worker runs
`celery -A config worker`. Schedule `python manage.py migrate --noinput` as a
single explicit operation with `CLARUS_PROCESS_ROLE=migrate`, the five `DB_*`
connection variables and `DJANGO_SECRET_KEY`. The runtime uses the same image
with `CLARUS_PROCESS_ROLE` unset. Allow container shutdown to outlast Gunicorn's
graceful timeout and any Celery tasks expected to finish on shutdown.

`GET` and `HEAD /health/` report liveness with any Host, including an IP and
port from a load balancer probe. `python manage.py readiness` reports dependency
status with an exit code and a default deadline of five seconds per probe.
Use `--timeout` with a value from 1 to 30 seconds. Run readiness as an
operational check independent of the API container health check.

The image contains collected assets at `/app/staticfiles` for a static file
server. Gunicorn serves Django requests. The Compose media volume is for local
document processing. To intentionally refresh the hashed runtime lock, run
`uv pip compile requirements.txt --generate-hashes --python-version 3.13
--only-binary=:all: --output-file requirements.lock`.

## Verification

```bash
pytest
node --test backend/tests/js/*.test.mjs
ruff check .
ruff format --check .
python backend/manage.py spectacular --validate --fail-on-warn
```

Node 24 is sufficient; no `npm install` is needed. In the existing Windows venv
from WSL, use `venv/Scripts/python.exe -m pytest` and
`node.exe --test backend/tests/js/*.test.mjs`.
Tests forbid real OpenAI clients. Python tests need PostgreSQL + pgvector.

## Static files and production

Production requires HTTPS, `CACHE_URL` and the existing production environment
variables. For non-container installations, set `STATIC_ROOT` to a
deployment-owned output directory, run
`python backend/manage.py collectstatic --settings=config.settings.production --noinput`,
and configure the web server/reverse proxy to serve `/static/` from that directory.
Do not serve private Document storage as public static files. No static serving
package or reverse-proxy configuration is installed by this project.

WSGI, ASGI and Celery default to production settings and fail if required production
configuration is missing. For a local worker, explicitly export
`DJANGO_SETTINGS_MODULE=config.settings.development`; `manage.py` retains its local
development default. Production additionally requires `CLARUS_INSTITUTION_AI_RATE`,
an explicitly approved positive request rate shared by Chat, Widget and integration.
See [security policy and deployment runbook](docs/security.md) for configuration,
limits, residual risks and `check --deploy`. BK-021 evidence is in the
[implementation report](docs/bk-021-security-hardening-report.md).

See [Web Chat architecture and smoke tests](docs/architecture/web-chat.md),
[API](docs/architecture/api.md), and
[institutional ownership](docs/architecture/institutional-ownership.md).

Public institutional chatbots can be embedded on external websites without visitor
accounts. See the [Widget publishing and integration guide](docs/widget.md).


Institutional backends can use their own authenticated employee identities without
Clarus accounts. See the [institutional integration guide](docs/integrations.md)
for server-side credential exchange, temporary sessions, persistent identity-owned
history and credential rotation. Authenticated iframe embedding is deferred.

Institutional administrators can open /painel/ from Chat to manage Documents,
Assistants, institutional users and authorized Feedback. The Analytics panel uses
canonical v5: monthly H cohort metrics, quarterly F, and unavailable T. Feedback
keeps exact current-state semantics in a separate card. New v4 publication and
budget writers are permanently retired; historical v4 remains read-only.

**Sensitive disclosure remains code-locked with all gates closed.** A contract
choice does not authorize production. The [historical R1/R2 mechanism](docs/bk-019-r1-r2-remediation.md)
and [current canonical contract](docs/architecture/api.md) document protected
Conversation contributions, immutable releases and privacy exclusions. F05 uses
closed grammar and five categories with independent human certification still
pending. No production domains or privacy profiles are configured. Details of
F05–F08, UUIDv4, v1 retirement and operational prerequisites appear below.

Apply migrations using the normal deployment procedure.
The [N1 operational-coverage protocol](docs/bk-019-n1-coverage-remediation.md)
now requires independently recorded global configuration intervals. Individual
classification errors are internal diagnostics and cannot disable monthly themes.
An enabled interval is provisional until closed and independently certified;
unknown history/deployments fail closed. No enabled history is backfilled.
The new `knowledge_gap_capture` command is server-only and cannot enable
publication. Production capture still defaults off, its revision is empty, and
all Analytics release gates remain closed.
Capture is separately authorized by server setting
`CLARUS_KNOWLEDGE_CAPTURE_ENABLED=False` by default. The operator command
`python backend/manage.py analytics_monthly --cleanup-only` removes expired marks
without publication: the earlier of first publication + 30 days or UTC month
closure + 45 days. A durable deadline per institution/month only decreases:
increasing settings, removing publications or changing definition/taxonomy versions
cannot reactivate expired marks. Migration `0007` backfills existing scopes and
blocks rollback once deadlines exist. Cleanup reports status, UTC completion time,
actual deleted marks, processed scopes and affected scopes; verify exit code 0,
`status=success` and a recent `completed_at` in the job log.
`--check-retention` remains read-only and verifies parameters, not scheduling.
The normal command cleans before reaching the permanently retired v4 writer; it cannot publish. There is no force/enable bypass. An external periodic job must be installed and verified; none is supplied
as an active schedule. See [N2/D8 retention policy and operations](docs/bk-019-d8-retention-remediation.md).
Operational BK-018 summary and BK-017 Feedback report remain unchanged. Django
Admin stays internal. Configure trusted HTTPS and SMTP before invitations.
See [institutional administration](docs/institutional-administration.md) and
[Accounts contracts](docs/architecture/accounts.md).

Node v24.14.0 verification uses bounded tests without npm dependencies:

```bash
node --test --test-timeout=30000 backend/tests/js/*.test.mjs
```

The Node suite exits naturally without force-exit; timeout bounds do not replace resource cleanup.


BK-019 uses **Analytics v5 as its canonical contract**, by approved D-N1(a).
The institutional panel consumes `GET /api/institution/analytics/cohorts/`:
H is the protected monthly Conversation volume/question intensity histogram;
F is the protected quarterly proportion of answered Conversations with fallback;
T is the thematic family and remains blocked. P2, W=7 elapsed days from first USER
(end exclusive), L1=60 for T and exact rational accounting remain unchanged.
Intervals and unavailable states expose no raw data; unavailable never means zero.
The v4 endpoint remains historical read-only. Its snapshot and budget writers are
permanently retired, without a reactivation setting; historical releases and
conservative v4/v5 composition barriers remain intact.

The privacy unit is one **Conversation**, not a person. Multiple Conversations
per person are not bounded. Feedback ratings/comments/timestamps/counts/rates
remain exact, authorized separately and outside H/F/T DP. Authorized `last_login`
and secondary sequential IDs also remain outside that guarantee.

F05 implements the closed grammar, five-category taxonomy, full structural census,
retention and prospective preparation. Technical tests do not constitute independent
human certification, utility validation, domain approval or institutional approval.
`DOMAIN_POLICIES=()` remains the default. F06 provides UUIDv4 public
Conversation/Message IDs for Chat, Widget and BK-016 v2, preserving internal PK/FK;
BK-017 exposes no correlatable Message locator. **F07 removed BK-016 v1 routes
from code.** Real ingress cutover has not been demonstrated because no production
exists. Earlier F06 reports are preserved with supersession notes.

F07 provides monthly preparation, safe cleanup, append-only ledger verification,
checkpoint/journal/latest-position protocol v2, conservative quarantine (R-02),
RV1 synchronization and restricted recovery without redraw. A trusted independent
external authority, scheduler, backup/restore, alerts and deployment are still
operational dependencies. All real release gates remain closed and production
privacy/cohort profiles remain absent. No production release is authorized.

See [F08 acceptance, risks and two independent milestones](docs/bk-019-f08-acceptance.md),
[F08 reconciliation](docs/bk-019-f08-reconciliation.md),
[F05 structural contract](docs/bk-019-f05-structural-contract.md),
[F06 historical report](docs/bk-019-f06-implementation-report.md) and
[F07 operations runbook](docs/bk-019-f07-operations-runbook.md).


## BK-022 — Observabilidade operacional

Eventos `clarus.events/1` em JSONL/stderr, correlação HTTP/Celery, diagnóstico documental e de IA e métricas derivadas por `operational_metrics`. [Runbook](docs/bk-022-observability-runbook.md) e [relatório/evidências](docs/bk-022-implementation-report.md). Não há endpoint público, dashboard ou infraestrutura produtiva de coleta/retencão provisionada por esta implementação. Logs exatos são para operação de plataforma, fora do Analytics institucional.
