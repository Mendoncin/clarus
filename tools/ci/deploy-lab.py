"""Exercise an unpublished C7 release with real host and application processes."""

import hashlib
import json
import os
import re
import runpy
import shlex
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import time
import traceback
from datetime import datetime, timedelta, timezone
from http.client import HTTPSConnection
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
D = runpy.run_path(str(ROOT / "tools/ci/deployment-host.py"))
H, ARTIFACT = D["HOST"], D["artifact"]
sh, out, say, until = (D[k] for k in ("sh", "out", "say", "until"))
LAB, OPS, PLAN, UNIT = (D[k] for k in ("LAB", "OPS", "PLAN", "UNIT"))
sql, ids = H["sql"], H["ids"]
HOST, BUCKET = "clarus.test", "clarus-lab"
CAPSULE = LAB / "c7-control"
CORPORA = ("Atlas C7: atendimento às 8h.", "Boreal C7: atendimento às 17h.")
MIGRATION = "documents.0010_source_recovery"

# Both endpoints use the same private CA as the PostgreSQL/SSM laboratory.
# The provider implements the wire responses exercised by the real SDK.
AWS = (
    ("import os\nos.environ['S3_IGNORE_SUBDOMAIN_BUCKETNAME'] = 'true'\n" + H["SEED"])
    .replace(
        "app = DomainDispatcherApplication(create_backend_app)",
        """
from werkzeug.wrappers import Request, Response
from uuid import uuid4
backend = DomainDispatcherApplication(create_backend_app)
def app(environ, start):
    request = Request(environ)
    if request.path not in ("/v1/responses", "/v1/embeddings"):
        return backend(environ, start)
    params = json.load(open("/lab/parameters.json"))
    if request.headers.get("Authorization") != "Bearer " + params["openai"]:
        return Response(status=401)(environ, start)
    model = request.json["model"]
    print("synthetic provider " + request.path, flush=True)
    if request.path.endswith("embeddings"):
        inputs = request.json["input"]
        result = {"object": "list", "model": model,
                  "usage": {"prompt_tokens": 1, "total_tokens": 1},
                  "data": [{"object": "embedding", "index": n,
                            "embedding": [1.0] + [0.0] * 1535}
                           for n, _ in enumerate(inputs if isinstance(inputs, list) else [inputs])]}
    else:
        corpus = [fact for fact in __CORPORA__ if fact in request.json["input"]]
        if len(corpus) != 1:
            return Response(status=422)(environ, start)
        result = {"id": "resp_" + uuid4().hex, "object": "response", "status": "completed",
                  "model": model, "created_at": time.time(), "error": None,
                  "incomplete_details": None, "parallel_tool_calls": False,
                  "tool_choice": "auto", "tools": [], "usage": {
                      "input_tokens": 1, "output_tokens": 1, "total_tokens": 2},
                  "output": [{"id": "msg_" + uuid4().hex, "type": "message",
                              "role": "assistant", "status": "completed",
                              "content": [{"type": "output_text",
                                           "text": corpus[0], "annotations": []}]}]}
    return Response(json.dumps(result), content_type="application/json")(environ, start)
""",
    )
    .replace("__CORPORA__", repr(CORPORA))
    .replace(
        'print("seeded", flush=True)',
        """
s3 = boto3.client("s3", endpoint_url="http://127.0.0.1:8081", region_name="sa-east-1",
                  aws_access_key_id="x", aws_secret_access_key="x")
s3.create_bucket(Bucket="clarus-lab", CreateBucketConfiguration={"LocationConstraint": "sa-east-1"})
s3.put_bucket_versioning(Bucket="clarus-lab", VersioningConfiguration={"Status": "Enabled"})
print("seeded", flush=True)
""",
    )
)

S3_INVENTORY = """
import boto3, hashlib, json
client = boto3.client("s3", endpoint_url="http://127.0.0.1:8081", region_name="sa-east-1",
                      aws_access_key_id="synthetic", aws_secret_access_key="synthetic")
bucket = "clarus-lab"
rows = []
for page in client.get_paginator("list_object_versions").paginate(Bucket=bucket):
    assert not page.get("DeleteMarkers")
    for obj in page.get("Versions", []):
        response = client.get_object(Bucket=bucket, Key=obj["Key"], VersionId=obj["VersionId"])
        content = response["Body"].read()
        assert len(content) == obj["Size"]
        rows.append([obj["Key"], obj["VersionId"], len(content), hashlib.sha256(content).hexdigest()])
print(json.dumps(sorted(rows)))
"""

SEED_DATA = """
import json
from apps.accounts.models import User
from apps.assistants.models import Assistant
from apps.conversations.models import Conversation, Message
from apps.documents.models import Document
from apps.institutions.models import Institution
from rest_framework.authtoken.models import Token
for index in (1, 2):
    institution = Institution.objects.create(name=f"C7 Institution {index}", slug=f"c7-{index}")
    user = User.objects.create_user(f"c7-{index}@example.invalid", institution=institution, role="admin")
    assistant = Assistant.objects.create(institution=institution, name=f"C7 Assistant {index}",
                                        widget_enabled=True, widget_allowed_origins=["https://clarus.test"])
    conversation = Conversation.objects.create(institution=institution, user=user, assistant=assistant)
    Message.objects.create(conversation=conversation, role="user", content="Mensagem preservada no ensaio C7.")
    Message.objects.create(conversation=conversation, role="assistant", content="Histórico sintético C7.")
    document = Document.objects.create(institution=institution, assistant=assistant, name=f"C7 Source {index}")
    print(json.dumps([document.pk, str(conversation.public_id), str(assistant.public_id), Token.objects.create(user=user).key]))
"""

DATA_TABLES = {
    "institutions_institution": "id,slug,name",
    "accounts_user": "id,institution_id,email,role",
    "assistants_assistant": "id,institution_id,public_id,name",
    "documents_document": "id,institution_id,assistant_id,name",
    "documents_documentfile": "id,document_id,file,storage_token,storage_sha256,size",
    "conversations_conversation": "id,institution_id,assistant_id,user_id,public_id",
    "conversations_message": "id,conversation_id,public_id,role,content",
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def db(query):
    return sql(query, "clarus_local")


def dataset():
    result = {}
    for table, columns in DATA_TABLES.items():
        exists = db(f"select to_regclass('public.{table}') is not null")
        if exists == "t":
            result[table] = json.loads(
                db(
                    f"select coalesce(json_agg(t order by t.id), '[]') from (select {columns} from {table}) t"
                )
            )
    return result


def s3():
    return json.loads(out("docker", "exec", "lab-aws", "python", "-c", S3_INVENTORY))


def fingerprint():
    schema = db("select to_regclass('public.django_migrations') is not null")
    rows = (
        db("select app || '.' || name from django_migrations order by 1")
        if schema == "t"
        else ""
    )
    return digest(ARTIFACT.json_bytes([dataset(), rows, s3()]))


def fresh_proof(now, duration=1800):
    return {
        "verified_at": now.isoformat(),
        "expires_at": (now + timedelta(seconds=duration)).isoformat(),
    }


def dump_archive():
    return subprocess.check_output(
        [
            "docker",
            "exec",
            "lab-db",
            "pg_dump",
            "-U",
            "postgres",
            "--format=custom",
            "clarus_local",
        ]
    )


def check_archive(archive):
    archive.seek(0)
    subprocess.run(
        ["docker", "exec", "-i", "lab-db", "pg_restore", "--file=/dev/null"],
        stdin=archive,
        capture_output=True,
        check=True,
    )


def http(method, path, body=None, headers=None):
    ca = "/srv/clarus/caddy/caddy/pki/authorities/local/root.crt"
    connection = HTTPSConnection(
        HOST,
        context=ssl.create_default_context(cafile=ca),
        timeout=40,
    )
    try:
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()


def attest(command):
    request = json.load(sys.stdin)
    plan = request["plan"]
    operation = plan["operation"]
    assert re.fullmatch(r"[a-f0-9]{32}", operation)
    point = CAPSULE / ("backup-" + operation)
    record, dump, inventory = (
        point.with_suffix(ext) for ext in (".json", ".dump", ".s3")
    )
    now = datetime.now(timezone.utc)
    fault_path = CAPSULE / "fault"
    fault = fault_path.read_text() if fault_path.exists() else ""
    if command == "source":
        return {"fingerprint": fingerprint()}
    if command == "preflight":
        assert plan["identity"]["environment"] == "staging"
        assert db("select extname from pg_extension where extname='vector'") == "vector"
        s3()
        return {
            "rds": True,
            "s3": True,
            "secrets": True,
            "certificates": True,
            "compatibility": True,
            "writers_controlled": True,
            "origin_present": (LAB / "installed").is_file(),
        }
    if command == "backup":
        if fault == "absent":
            return {}
        if not record.exists():
            assert fingerprint() == plan["source"]
            with dump.open("xb") as stream:
                stream.write(dump_archive())
            with dump.open("rb") as stream:
                check_archive(stream)
            inventory.write_bytes(ARTIFACT.json_bytes(s3()))
            proof = {
                "identity": plan["identity"],
                "source": plan["source"],
                "operation": operation,
                "database_point": point.name,
                "document_inventory": digest(inventory.read_bytes()),
                "evidence_sha256": digest(dump.read_bytes()),
                "verified": True,
                "restorable": True,
                **fresh_proof(now, 60 if fault == "short-backup" else 1800),
            }
            record.write_bytes(ARTIFACT.json_bytes(proof))
        proof = json.loads(record.read_bytes())
        proof["verified"] = (
            fault != "invalid" and digest(dump.read_bytes()) == proof["evidence_sha256"]
        )
        return proof
    if command == "revalidate-backup":
        saved = json.loads(record.read_bytes())
        challenge = request["challenge"]
        available = dump.is_file() and inventory.is_file()
        same = available and (
            digest(dump.read_bytes()) == saved["evidence_sha256"]
            and digest(inventory.read_bytes()) == saved["document_inventory"]
        )
        if same:
            with dump.open("rb") as stream:
                check_archive(stream)
        return {
            "binding": challenge,
            "available": available,
            "integrity_verified": same,
            "eligible": saved == plan["backup"]
            and challenge["original_sha256"] == digest(record.read_bytes()),
            "evidence_sha256": digest(ARTIFACT.json_bytes(challenge)),
            **fresh_proof(now),
        }
    if command == "smoke":
        status, headers, _ = http("GET", "/health/")
        asset, _, content = http("GET", "/static/widget/widget.css")
        return {
            "passed": fault != "smoke"
            and status == asset == 200
            and headers.get("X-Content-Type-Options") == "nosniff"
            and bool(content)
        }
    if command == "forward":
        # The real operator admits only progress in the recorded migration graph.
        return {"compatible": request["schema"]["pending"] in ([], [MIGRATION])}
    raise ValueError("unknown laboratory attestation request")


def lab_identity(repository, name, output):
    commit, digest_oci, created = (output / (name + ".identity")).read_text().split()
    base = repository + "@" + digest_oci
    # BuildKit otherwise tries to resolve the OCI digest at a registry.
    # The alias is created from the exact imported digest on this idle daemon.
    local_base = "clarus-c7-source:" + commit
    sh("docker", "image", "tag", base, local_base)
    image_id = out("docker", "image", "inspect", "-f", "{{.Id}}", base)
    context = LAB / name
    context.mkdir()
    shutil.copyfile(LAB / "aws/ca.pem", context / "ca.pem")
    (context / "ca.pem").chmod(0o644)
    additions = ""
    if name == "N-1":
        for script in ("reconcile_periodic.py", "worker_supervisor.py"):
            (context / script).write_bytes(
                subprocess.check_output(
                    ["git", "show", f"{commit}:deploy/bk024-p4/{script}"],
                    cwd=ROOT,
                )
            )
        additions = "COPY --chmod=0555 reconcile_periodic.py worker_supervisor.py /opt/clarus/\n"
    version = "c7-lab" if name == "N" else "c7-lab-historical"
    (context / "Dockerfile").write_text(
        f"FROM {local_base}\nCOPY ca.pem /lab-ca.pem\n{additions}"
        f"LABEL org.opencontainers.image.revision={commit} "
        f"org.opencontainers.image.version={version} org.opencontainers.image.created={created} "
        f"org.clarus.capture-contract={ARTIFACT.CONTRACT} org.clarus.lab.base={digest_oci}\n"
        "ENV AWS_ACCESS_KEY_ID=synthetic AWS_SECRET_ACCESS_KEY=synthetic AWS_EC2_METADATA_DISABLED=true "
        f"AWS_ENDPOINT_URL_SSM=https://{H['SSM']} AWS_CA_BUNDLE=/lab-ca.pem "
        f"CLARUS_S3_CA_FILE=/lab-ca.pem SSL_CERT_FILE=/lab-ca.pem OPENAI_BASE_URL=https://{H['SSM']}/v1\n"
    )
    tag = repository + ":lab-" + name
    sh("docker", "build", "--provenance=false", "-t", tag, context)
    refs = json.loads(
        out("docker", "image", "inspect", "-f", "{{json .RepoDigests}}", tag)
    )
    base_layers = json.loads(
        out("docker", "image", "inspect", "-f", "{{json .RootFS.Layers}}", base)
    )
    lab_layers = json.loads(
        out("docker", "image", "inspect", "-f", "{{json .RootFS.Layers}}", tag)
    )
    assert lab_layers[: len(base_layers)] == base_layers
    assert out("docker", "image", "inspect", "-f", "{{.Id}}", local_base) == image_id
    (reference,) = [r for r in refs if r.startswith(repository + "@")]
    tree = out("git", "rev-parse", commit + "^{tree}", cwd=ROOT)
    identity = dict(
        commit=commit,
        tree=tree,
        version=version,
        created=created,
        image=reference.split("@", 1)[1],
    )
    migrations = ARTIFACT.image_migrations(
        lambda *args: subprocess.check_output(args), reference, identity
    )
    if name == "N":
        assert (
            migrations
            == json.loads((output / "N-release/manifest.json").read_bytes())[
                "migrations"
            ]
        )
    else:
        expected = {}
        for script in ("reconcile_periodic.py", "worker_supervisor.py"):
            installed = subprocess.check_output(
                [
                    "docker",
                    "run",
                    "--rm",
                    "--network",
                    "none",
                    reference,
                    "cat",
                    "/opt/clarus/" + script,
                ]
            )
            assert installed == (context / script).read_bytes()
        for path in out(
            "git", "ls-tree", "-r", "--name-only", commit, "backend/apps", cwd=ROOT
        ).splitlines():
            if ARTIFACT.MIGRATION.fullmatch(path):
                module = (
                    path.removeprefix("backend/").removesuffix(".py").replace("/", ".")
                )
                expected[module] = digest(
                    subprocess.check_output(
                        ["git", "show", f"{commit}:{path}"], cwd=ROOT
                    )
                )
        assert expected == {
            row["module"]: row["sha256"]
            for row in migrations.values()
            if row["module"].startswith("apps.")
        }
    files = {
        path: (
            0o755 if path in ARTIFACT.EXECUTABLE else 0o644,
            (OPS / path[4:]).read_bytes(),
        )
        for path in ARTIFACT.PATHS
    }
    release = output / (name + "-lab-release")
    builder = runpy.run_path(str(ROOT / "tools/ci/release.py"))
    seal = builder["write_release"](files, migrations, identity, release)
    say(
        f"{name}: Git {commit} tree {tree}, OCI {digest_oci}, laboratory OCI {identity['image']}, manifest {seal}"
    )
    (output / (name + "-lab-release.sha256")).write_text(seal + "\n")
    return seal, release, identity["image"], set(migrations)


def set_default(repository, image):
    path = Path("/etc/clarus/stack.env")
    values = H["lab_env"]()
    values.update(APP_REPOSITORY=repository, APP_SHA256=image.removeprefix("sha256:"))
    text = re.sub(
        r"^(APP_REPOSITORY|APP_SHA256)=.*$",
        lambda match: f"{match[1]}={values[match[1]]}",
        path.read_text(),
        flags=re.M,
    )
    path.write_text(text)


def prepare_lab(repository, output):
    _, source, _ = (output / "N.identity").read_text().split()
    H["setup"](repository + "@" + source, extend_image=False)
    CAPSULE.mkdir(mode=0o700)
    (LAB / "aws/seed.py").write_text(AWS)
    with Path("/etc/hosts").open("a") as stream:
        stream.write(f"\n127.0.0.1 {HOST}\n")
    sh(
        "docker",
        "network",
        "create",
        "-o",
        "com.docker.network.bridge.name=br-clarus-aws",
        "clarus_aws",
    )
    values = H["lab_secrets"]()
    owner = values.pop("owner")
    H["start_ssm"](values)
    H["start_database"](owner, values["app"])
    # Prevent the runtime's external bridge from reaching any Internet service.
    # Pulls and builds are performed by the daemon, outside this bridge.
    sh(
        "iptables",
        "-I",
        "DOCKER-USER",
        "-i",
        "br-clarus-aws",
        "!",
        "-o",
        "br-clarus-aws",
        "-j",
        "REJECT",
    )
    sh(
        "iptables",
        "-C",
        "DOCKER-USER",
        "-i",
        "br-clarus-aws",
        "!",
        "-o",
        "br-clarus-aws",
        "-j",
        "REJECT",
    )
    Path("/srv/clarus/.clarus-volume-v1").write_text(
        '{"version":1,"environment":"staging","volume_id":"vol-0123456789abcdef0","uuid":"c7-lab"}'
    )
    channel = Path("/etc/clarus/deploy-evidence")
    channel.write_text(
        f'#!/bin/sh\nexec /usr/bin/python3 {shlex.quote(__file__)} attest "$1"\n'
    )
    channel.chmod(0o700)


def check_roles():
    assert H["maintenance"]("verify_only").returncode == 0
    result = db(
        "select rolname || ':' || rolsuper || ':' || rolcreaterole || ':' || rolcreatedb "
        "from pg_roles where rolname in ('clarus_app','clarus_owner') order by 1"
    )
    assert result.splitlines() == [
        "clarus_app:false:false:false",
        "clarus_owner:false:false:false",
    ]
    assert db("select pg_has_role('clarus_app','clarus_owner','member')") == "f"
    assert db("select extname from pg_extension where extname='vector'") == "vector"
    say("owner and app are distinct limited identities; grants and pgvector verified")


def request(method, route, expected, token=None, data=None, headers=None):
    headers = dict(headers or {})
    if token:
        headers["Authorization"] = token
    if isinstance(data, dict):
        headers["Content-Type"] = "application/json"
        data = json.dumps(data)
    status, _, payload = http(method, route, data, headers)
    assert status == expected, (method, route, status, expected)
    return payload


def fixture():
    result = subprocess.run(
        [
            "docker",
            "exec",
            ids()["api"],
            "python",
            "manage.py",
            "shell",
            "-v",
            "0",
            "-c",
            SEED_DATA,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return [
        json.loads(row) for row in result.stdout.splitlines() if row.startswith("[")
    ]


def extra_documents(rows):
    source_ids = [int(document) for document, _, _, _ in rows]
    code = f"""
import json
from apps.documents.models import Document
print(json.dumps([
    Document.objects.create(institution_id=doc.institution_id, assistant_id=doc.assistant_id,
                            name='C7 compatible image return').pk
    for doc in Document.objects.filter(pk__in={source_ids}).order_by('id')
]))
"""
    response = out(
        "docker",
        "exec",
        ids()["api"],
        "python",
        "manage.py",
        "shell",
        "-v",
        "0",
        "-c",
        code,
    )
    return [
        (doc, "", "", old[3])
        for doc, old in zip(json.loads(response), rows, strict=True)
    ]


def upload(rows):
    hashes = []
    for (document, _, _, token), fact in zip(rows, CORPORA, strict=True):
        content = (f"Documento sintético {document}. {fact}\n" * 10).encode()
        boundary = "clarus-c7-boundary"
        body = (
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="source.txt"\r\n'
                "Content-Type: text/plain\r\n\r\n"
            ).encode()
            + content
            + f"\r\n--{boundary}--\r\n".encode()
        )
        route = f"/api/documents/{document}/file/"
        request(
            "POST",
            route,
            201,
            "Token " + token,
            body,
            {"Content-Type": "multipart/form-data; boundary=" + boundary},
        )
        assert request("GET", route, 200, "Token " + token) == content
        hashes.append(digest(content))
    return hashes


def pending_runtime(repository, release):
    sh("systemctl", "stop", UNIT)
    assert not ids()
    if release:
        fingerprint, _, image, _ = release
        root = PLAN.parent / "releases" / fingerprint / "ops"
        env = H["lab_env"]() | {"APP_REPOSITORY": repository, "APP_SHA256": image[7:]}
    else:
        root, env = OPS, H["lab_env"]()
    sh(root / "systemd/prepare", cwd=root, env=env)
    cmd = ["docker", "compose", "-f", root / "compose.yaml"]
    sh(*cmd, "up", "-d", "--wait", "broker", "cache", "api", "ingress", env=env)
    assert set(ids()) == {"broker", "cache", "api", "ingress"}


def schema_definition():
    # Exclude pg_dump's random restrict key. Compare constraints, columns and
    # ownership in B in addition to the full django_migrations ledger.
    text = out(
        "docker",
        "exec",
        "lab-db",
        "pg_dump",
        "-U",
        "postgres",
        "--schema-only",
        "clarus_local",
    )
    return digest(
        "\n".join(
            line
            for line in text.splitlines()
            if not line.startswith(("\\restrict ", "\\unrestrict "))
        ).encode()
    )


def wait_processed(expected=2):
    def processed():
        return db(
            "select count(*) from documents_document where status='ready' and index_status='done'"
        ) == str(expected)

    until(processed, 150, "two broker tasks processed and indexed")
    assert db("select count(distinct document_id) from documents_chunk") == str(
        expected
    )
    say(f"{expected} documents reached ready/done and have pgvector chunks")


def exercise_chat_widget(rows, hashes):
    sessions = {}
    for (document, conversation, public, token), expected, fact in zip(
        rows, hashes, CORPORA, strict=True
    ):
        assert (
            digest(
                request(
                    "GET", f"/api/documents/{document}/file/", 200, "Token " + token
                )
            )
            == expected
        )
        request("GET", "/chat/", 302)
        msg = {"content": "Qual é o horário de atendimento?"}
        payload = request(
            "POST",
            f"/api/conversations/{conversation}/messages/",
            201,
            "Token " + token,
            msg,
        )
        turn = json.loads(payload)
        assert turn["assistant_message"]["content"] == fact
        documents = dataset()["documents_document"]
        institution = next(
            row["institution_id"] for row in documents if row["id"] == document
        )
        allowed = {
            row["id"]: row["name"]
            for row in documents
            if row["institution_id"] == institution
        }
        sources = turn["assistant_message"]["sources"]
        assert sources and all(
            allowed.get(source["document_id"]) == source["document_name"]
            for source in sources
        )
        request("GET", f"/widget/{public}/", 200)
        headers = {"Origin": "https://" + HOST}
        base = f"/api/widget/{public}/"
        session = json.loads(
            request("POST", base + "sessions/", 201, data={}, headers=headers)
        )
        sessions[public] = session["token"]
        payload = request(
            "POST", base + "messages/", 201, "Widget " + session["token"], msg, headers
        )
        reply = json.loads(payload)["assistant_message"]
        assert reply["content"] == fact
        assert reply["sources"] and all(
            source["document_name"] in allowed.values() for source in reply["sources"]
        )
    assert_isolation(rows, sessions)
    logs = out("docker", "logs", "lab-aws")
    assert (
        "synthetic provider /v1/responses" in logs
        and "synthetic provider /v1/embeddings" in logs
    )
    say(
        "Both institutions answered Chat and Widget from their own corpus; cross-access denied in both directions"
    )


def assert_isolation(rows, sessions):
    before = dataset()
    body = json.dumps({"content": "Acesso cruzado de teste"})
    for own, foreign in (rows, rows[::-1]):
        own_document, own_conversation, own_public, token = own
        document, conversation, public, _ = foreign
        auth = {"Authorization": "Token " + token, "Content-Type": "application/json"}
        for method, route, data in (
            ("GET", f"/api/documents/{document}/", None),
            ("GET", f"/api/documents/{document}/file/", None),
            ("DELETE", f"/api/documents/{document}/", None),
            ("GET", f"/api/conversations/{conversation}/", None),
            ("POST", f"/api/conversations/{conversation}/messages/", body),
        ):
            assert http(method, route, data, auth)[0] == 404, (method, route)
        for route, present, absent in (
            ("documents", own_document, document),
            ("conversations", own_conversation, conversation),
        ):
            response = json.loads(
                request("GET", f"/api/{route}/", 200, "Token " + token)
            )
            items = response["results"] if isinstance(response, dict) else response
            visible = {str(item["id"]) for item in items}
            assert str(present) in visible and str(absent) not in visible, route
        headers = {
            "Origin": "https://" + HOST,
            "Content-Type": "application/json",
            "Authorization": "Widget " + sessions[own_public],
        }
        assert http("POST", f"/api/widget/{public}/messages/", body, headers)[0] == 404
        assert http("GET", f"/api/documents/{own_document}/")[0] == 401
    assert dataset() == before


def qualify(scenario, repository, output):
    assert os.getuid() == 0 and (
        os.getenv("RUNNER_ENVIRONMENT") == "github-hosted"
        or Path("/.dockerenv").exists()
    ), "a disposable systemd host is required"
    assert out("ps", "-p", "1", "-o", "comm=") == "systemd" and not out(
        "docker", "ps", "-aq"
    )
    assert not PLAN.exists() and not Path("/etc/clarus/stack.env").exists()
    prepare_lab(repository, output)
    target = lab_identity(repository, "N", output)
    old = lab_identity(repository, "N-1", output) if scenario != "C" else None
    if old:
        old_seal, old_path, old_image, _ = old
        set_default(repository, old_image)
        if scenario == "A":
            # The historical image has no document_recovery_status command.
            # Bootstrap it with its own image and migrations, through maintenance
            # and the real unit. Only the update runs through the C6 operator.
            assert "document_recovery_status" not in out(
                "docker",
                "run",
                "--rm",
                "--network",
                "none",
                repository + "@" + old_image,
                "ls",
                "/app/apps/documents/management/commands",
            )
            for command in ("migrate", "grants", "verify_only"):
                assert H["maintenance"](command).returncode == 0
            H["start"](check=False)
            until(
                lambda: D["show"]("ActiveState") == "active" and H["healthy"](),
                180,
                "historical systemd boot with the shipped readiness checks",
            )
        else:
            assert D["operator"]("deploy", old_seal, 601, release=old_path)[0] == 0
    rehearse(scenario, repository, output, target, old)


def rehearse(scenario, repository, output, target, old):
    target_seal, target_path, image, migrations = target

    def operation(action, number=None, release=target, **options):
        seal, directory, _, _ = release
        return D["operator"](action, seal, number, release=directory, **options)[0]

    def fault(value=""):
        (CAPSULE / "fault").write_text(value)

    if old:
        old_seal, old_path, old_image, old_migrations = old
        assert migrations - old_migrations == (
            {MIGRATION} if scenario == "A" else set()
        )
        assert not old_migrations - migrations
        assert D["show"]("ActiveState") == "active" and H["healthy"]()
        assert (
            len(ids()) == 6
            and out("docker", "inspect", "-f", "{{.Config.Image}}", ids()["api"])
            == repository + "@" + old_image
        )
        if scenario == "B":
            D["supervised"](old_seal, release=old_path)
        assert set(D["schema_rows"]()) == old_migrations
        (LAB / "installed").touch()
        rows = fixture()
        hashes = upload(rows)
        wait_processed()
        exercise_chat_widget(rows, hashes)
        pending_runtime(repository, old if scenario == "B" else None)
        queued_hashes = upload(extra_documents(rows))
        before, before_objects = dataset(), s3()
        assert len(before_objects) == 4
        assert sorted(row[-1] for row in before_objects) == sorted(
            hashes + queued_hashes
        )
        say(
            f"preservation baseline rows={ {k: len(v) for k, v in before.items()} } objects={before_objects}"
        )

    set_default(repository, image)
    before_schema = D["schema_rows"]() if old else []
    if scenario == "A":
        fault("absent")
        assert operation("deploy", 701) == 1
        assert (
            D["state"]("stopping")["stop"] == "stopped"
            and D["schema_rows"]() == before_schema
        )
        fault("invalid")
        assert operation("resume") == 1
        assert (
            D["state"]("stopping")["stop"] == "stopped"
            and D["schema_rows"]() == before_schema
        )
        fault()
        assert operation("resume", handoff_cut="phase:prepared") == 130
        prepared = D["state"]("prepared")
        assert D["schema_rows"]() == before_schema and not ids()
        assert prepared["queue"] == {"queued": 2, "unacked": 0, "unacked_index": 0}
        assert operation("resume", handoff_cut="migrate") == 130
        assert D["state"]("deploying")["backup"] == prepared["backup"]
        assert D["schema_rows"]() == before_schema
        db(
            "create function public.c7_fail_ddl() returns event_trigger language plpgsql as $$ "
            "begin raise exception 'C7 injected migration failure'; end $$; "
            "create event trigger c7_fail_ddl on ddl_command_start when tag in ('ALTER TABLE') "
            "execute function public.c7_fail_ddl()"
        )
        try:
            assert operation("resume") == 1
            assert (
                D["state"]("deploying")["stop"] == "stopped"
                and D["schema_rows"]() == before_schema
            )
        finally:
            db("drop event trigger c7_fail_ddl; drop function public.c7_fail_ddl()")
        assert operation("resume") == 0
        assert D["state"]("completed")["backup"] == prepared["backup"]
    elif scenario == "B":
        definition = schema_definition()
        daemon = int(D["show"]("MainPID", "docker.service"))
        try:
            assert (
                operation(
                    "deploy", 702, on_prompt=lambda _: os.kill(daemon, signal.SIGSTOP)
                )
                == 1
            )
            assert D["state"]("stopping")["stop"] == "UNKNOWN"
        finally:
            os.kill(daemon, signal.SIGCONT)
        assert D["schema_rows"]() == before_schema
        fault("short-backup")
        assert operation("resume", handoff_cut="health_before_start") == 130
        pending = D["state"]("deploying")
        assert not pending["migration_attempted"] and pending["queue"]["queued"] == 2
        assert D["schema_rows"]() == before_schema
        expiry = datetime.fromisoformat(pending["backup"]["expires_at"]).timestamp()
        time.sleep(max(0, expiry - time.time() + 0.2))
        fault()
        assert operation("resume", mode="refuse-revalidation") == 1
        assert operation("resume") == 0
        after = D["state"]("completed")
        assert (
            after["backup"] == pending["backup"]
            and len(after["backup_revalidations"]) == 1
        )
        assert after["origin"]["manifest_sha256"] == old_seal
        assert schema_definition() == definition and D["schema_rows"]() == before_schema
        (output / "plan-forward.json").write_bytes(PLAN.read_bytes())
    else:
        with H["holding_lock"]():
            assert operation("deploy", 703) == 1 and not PLAN.exists()
        with socket.socket() as port:
            port.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            port.bind(("0.0.0.0", 443))
            port.listen()
            assert (
                operation("deploy", 703) == 1
                and D["state"]("stopping")["stop"] == "incomplete"
            )
        assert db("select to_regclass('public.django_migrations') is null") == "t"
        drift = CAPSULE / "drift"
        drift.write_text(
            "#!/bin/sh\nexec docker exec lab-db psql -X -q -v ON_ERROR_STOP=1 "
            "-U postgres -d clarus_local -c "
            "'GRANT TRUNCATE ON documents_document TO clarus_app'\n"
        )
        drift.chmod(0o700)
        assert (
            operation("resume", handoff_cut="verify_grants", checkpoint_hook=drift) == 1
        )
        assert D["state"]("deploying")["step"] == "grants" and not ids()
        assert (
            db(
                "select has_table_privilege('clarus_app','documents_document','truncate')"
            )
            == "t"
        )
        outage = CAPSULE / "block-database"
        outage.write_text("#!/bin/sh\nexec docker pause lab-db\n")
        outage.chmod(0o700)
        try:
            assert (
                operation(
                    "resume", handoff_cut="health_before_start", checkpoint_hook=outage
                )
                == 1
            )
            assert D["state"]("deploying")["step"] == "readiness"
            assert "api" not in ids() and "ingress" not in ids()
        finally:
            if out("docker", "inspect", "-f", "{{.State.Paused}}", "lab-db") == "true":
                sh("docker", "unpause", "lab-db")
        fault("smoke")
        assert operation("resume") == 1
        assert (
            D["state"]("deploying")["ingress_stop"] == "stopped"
            and not D["port_open"]()
        )
        fault()
        assert operation("resume", handoff_cut="supervise") == 130
        pending = D["state"]("handoff")
        running = ids()
        assert operation("resume", owner_authorized=False) == 0
        assert (
            ids() == running
            and D["state"]("completed")["handoff"] == pending["handoff"]
        )
        sealed = PLAN.read_bytes()
        assert operation("resume", owner_authorized=False) == 0
        assert PLAN.read_bytes() == sealed and ids() == running

    check_roles()
    D["supervised"](target_seal, release=target_path)
    assert set(D["schema_rows"]()) == migrations
    if old:
        assert dataset() == before and s3() == before_objects
        assert D["state"]("completed")["queue"]["queued"] == 2
    else:
        assert D["state"]("completed")["queue"]["queued"] == 0
        rows = fixture()
        hashes = upload(rows)

    wait_processed(4 if old else 2)
    exercise_chat_widget(rows, hashes)
    if scenario == "B":
        assert schema_definition() == definition
        pending_runtime(repository, target)
        upload(extra_documents(rows))
        preserved, objects = dataset(), s3()
        assert (
            operation("deploy", 704, old) == 0
        )  # New explicit UPGRADE literal bound to the old digest.
        returned = D["state"]("completed")
        assert (
            returned["target"]["manifest_sha256"] == old_seal
            and not returned["migration_attempted"]
        )
        assert returned["queue"] == {"queued": 2, "unacked": 0, "unacked_index": 0}
        assert D["schema_rows"]() == before_schema and schema_definition() == definition
        assert dataset() == preserved and s3() == objects
        D["supervised"](old_seal, release=old_path)
        wait_processed(6)
        exercise_chat_widget(rows, hashes)
        say(
            "explicitly authorized same-schema return used the previously verified N-1 OCI"
        )
    credentials = [*H["lab_secrets"]().values(), *(row[3] for row in rows)]
    logs = [out("journalctl", "-o", "cat", "--no-pager")]
    logs.extend(out("docker", "logs", container) for container in ids().values())
    assert all(secret not in log for secret in credentials for log in logs)
    evidence = D["state"]("completed")
    (output / "plan.json").write_bytes(PLAN.read_bytes())
    (output / "data.json").write_bytes(
        ARTIFACT.json_bytes(
            {
                "rows": {key: len(items) for key, items in dataset().items()},
                "objects": s3(),
                "target": evidence["target"],
                "queue": evidence["queue"],
                "systemd": evidence["supervision"],
            }
        )
    )
    say(f"C7 scenario {scenario}: PASS")


if __name__ == "__main__":
    if sys.argv[1] == "attest":
        try:
            print(json.dumps(attest(sys.argv[2])))
        except Exception:
            os.umask(0o077)
            with (CAPSULE / "attestation-errors.log").open("a") as errors:
                traceback.print_exc(file=errors)
            raise
    else:
        try:
            qualify(sys.argv[1], sys.argv[2], Path(sys.argv[3]))
        except Exception:
            print(H["evidence"](), file=sys.stderr)
            raise
