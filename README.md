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
configured Assistants, institutional users and authorized Feedback. Analytics v3
reports only Feedback counts/rates with UTC period and Assistant filters; private
Conversation/Message/fallback activity counts are not approved and are not calculated
or exposed. Earlier agent-authored statements of risk acceptance are superseded by
the [restricted product decision](docs/analytics-disclosure-decision.md). Exact
aggregates are not automatically anonymous; tenant isolation does not prevent
within-institution inference. Operational resource counts remain in the separate
BK-018 summary. The shared fallback classifier remains in all three conversation
channels. T05 recurring-theme identification is partial/pending product evolution;
its [Level 2 proposal](docs/architecture/knowledge-gap-categories-proposal.md) is not
implemented. Django Admin stays internal. Configure trusted HTTPS and Django SMTP
before invitations; delivery failure preserves accounts for controlled resend.
See [institutional administration](docs/institutional-administration.md) and
[Accounts contracts](docs/architecture/accounts.md).

Node v24.14.0 verification uses bounded tests without npm dependencies:

```bash
node --test --test-timeout=30000 backend/tests/js/*.test.mjs
```

The Node suite exits naturally without force-exit; timeout bounds do not replace resource cleanup.
