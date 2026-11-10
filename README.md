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
variables. Set `STATIC_ROOT` to a deployment-owned output directory, run
`python backend/manage.py collectstatic --settings=config.settings.production --noinput`,
and configure the web server/reverse proxy to serve `/static/` from that directory.
Do not serve private Document storage as public static files. No static serving
package or reverse-proxy configuration is installed by this project.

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
Assistants, institutional users and authorized Feedback. Analytics v4 provides
Utilization, Quality and Knowledge with a complete UTC month selector. Activity
uses immutable monthly publications, approximate bands, suppression and protected
fallback intervals; recurring gaps use a small controlled taxonomy captured at the
original turn. Feedback keeps its current-state semantics outside snapshots.

**Sensitive disclosure is disabled by default and code-locked pending privacy
review**, including the preexisting sequential public ID issue. Backend flags,
explicit privacy profiles, isolated test mode and release conditions are documented in
[the disclosure decision](docs/analytics-disclosure-decision.md). Implementation
is not production authorization or a claim of anonymity/end-to-end privacy.
The [R1/R2 numerical mechanism](docs/bk-019-r1-r2-remediation.md) clips each
Conversation/month, samples full-support discrete noise with secure randomness,
and accounts for immutable releases across metrics/months. Its proof is conditional
and excludes Feedback, public IDs and operational states. No production privacy
profile or budget is configured. A durable monthly reservation prevents resampling
across definitions, policy/key changes or snapshot deletion.
N2 remediation replaced broad keyword classification with a closed positive
language scoped to an explicitly reviewed Institution/Assistant domain. No
production domains are configured: uncertain, personal or unsupported questions
remain `unknown`. Themes additionally require independent classifier validation,
explicit product/privacy approval and dated domain approval; flags/test mode alone
do not authorize them. Version-1 classifications/snapshots are excluded without
historical question reconstruction. See the
[N2 remediation and evaluation report](docs/bk-019-n2-remediation-report.md),
[taxonomy policy](docs/architecture/knowledge-gap-categories-proposal.md),
[API v4](docs/architecture/api.md#bk-019-analytics-v4) and
[historical implementation report](docs/bk-019-v4-implementation-report.md).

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
The normal command cleans before attempting publication and has no force/enable
bypass. An external periodic job must be installed and verified; none is supplied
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


BK-019 F06 migrates Chat/Widget and secure BK-016 v2 public Conversation/Message
IDs to UUIDv4 while retaining internal PKs/FKs. BK-017 removes the Message locator.
**D10 is still open on legacy BK-016 pending operational consumer evidence and
cutover/sunset approval.** Feedback remains exact and outside Conversation-level
H/F/T DP; no person-level guarantee is claimed. Production gates stay disabled.
See [F06 report](docs/bk-019-f06-implementation-report.md) and
[F07 operator prerequisites](docs/bk-019-f06-runbook.md).

BK-019-F07 prepares operational commands, ledger audit and restricted deterministic
recovery while all publication gates remain closed. No production exists. See the
[F07 runbook](docs/bk-019-f07-operations-runbook.md) and
[technical report](docs/bk-019-f07-implementation-report.md).
