"""Static policy of the CI: pins, permissions, triggers, locks and lots."""

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/ci"))

import consolidate  # noqa: E402
import lots  # noqa: E402
import reference  # noqa: E402

WORKFLOWS = sorted((ROOT / ".github/workflows").glob("*.yml"))
# The approved F3 matrix. True means that the job also runs on push.
GATES = {
    ("bk022-contracts.yml", "source-contracts"): True,
    ("bk023-systemic.yml", "r1"): True,
    ("bk023-systemic.yml", "r2"): False,
    ("bk023-systemic.yml", "r3"): False,
    ("ci-gates.yml", "static"): True,
    ("ci-gates.yml", "migrations"): False,
    ("ci-gates.yml", "image"): False,
    ("ci-gates.yml", "grants"): False,
    ("ci-gates.yml", "ops"): False,
    ("ci-gates.yml", "ops-host"): False,
    ("ci-gates.yml", "repro-a"): False,
    ("ci-gates.yml", "repro-b"): False,
    ("ci-gates.yml", "repro-compare"): False,
    ("iac.yml", "validate"): True,
}
DEPLOY_QUALIFICATION = {"deploy-artifact", "deploy-interruptions", "deploy"}
MANUAL = {"plan", "lot", "consolidate", "browser", "valkey"} | DEPLOY_QUALIFICATION
PRODUCTION = "deploy-production.yml"
LABEL = "qualificacao-completa"
DEPLOY_LABEL = "qualificacao-deploy"
# The tests run the versions and hashes of the image. The only exception is Moto,
# whose dependencies cap pydantic below the runtime version.
RUNTIME_DRIFT = set()
P5_DRIFT = {"pydantic", "pydantic-core"}


def load(path):
    data = yaml.safe_load(path.read_text("utf-8"))
    data["on"] = data.pop(True)  # YAML 1.1 reads the key "on" as a boolean
    return data


def steps(data):
    return [step for job in data["jobs"].values() for step in job["steps"]]


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_workflow_is_pinned_and_unprivileged(path):
    text, data = path.read_text("utf-8"), load(path)
    for action in re.findall(r"uses:\s*(.+)", text):
        assert re.fullmatch(r"actions/[a-z-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+", action)
    for image in re.findall(r"^\s+image:\s*(\S+)$", text, re.MULTILINE):
        assert re.search(r"@sha256:[0-9a-f]{64}$", image)
    assert data["permissions"] == (
        {} if path.name == PRODUCTION else {"contents": "read"}
    )
    assert "secrets." not in text and "pull_request_target" not in data["on"]
    assert "schedule" not in data["on"]
    assert not re.search(r"\b(?:tofu|terraform)\s+(?:apply|destroy)\b", text)
    assert not re.search(
        r"(?i)\b(?:AWS_ACCESS_KEY_ID|AWS_SECRET_ACCESS_KEY|AWS_SESSION_TOKEN|AWS_PROFILE)\s*:",
        text,
    )
    assert "id-token:" not in text
    assert not re.search(r"docker (login|push)|--push|\bcontinue-on-error\b", text)
    assert "run_id" in data["concurrency"]["group"]
    for job in data["jobs"].values():
        assert job["runs-on"] == "ubuntu-24.04" and job["timeout-minutes"] <= 45
        assert "permissions" not in job
    for step in steps(data):
        uses, options = step.get("uses", ""), step.get("with", {})
        if uses.startswith("actions/checkout@"):
            assert options["persist-credentials"] is False
        elif uses.startswith("actions/setup-python@"):
            assert options["python-version"] == "3.13.18"
        elif uses.startswith("actions/upload-artifact@"):
            assert options["retention-days"] <= 30
            assert options["if-no-files-found"] == "error"
        # Event data reaches the shell through the environment only.
        assert "${{ github." not in step.get("run", "")
        assert "${{ inputs." not in step.get("run", "")
        assert "pip install" not in step.get("run", "")


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_labels_do_not_name_a_contract_version(path):
    data = load(path)
    names = [data["name"], *(step.get("name", "") for step in steps(data))]
    assert not [name for name in names if re.search(r"BK-\d+/\d+", name)]


def test_triggers_follow_the_approved_matrix():
    found = {}
    for path in WORKFLOWS:
        data = load(path)
        if path.name == PRODUCTION:
            assert set(data["on"]) == {"workflow_dispatch"}
            continue
        if path.name == "qualification.yml":
            assert set(data["on"]) == {"workflow_dispatch", "pull_request"}
            assert data["on"]["pull_request"] == {"types": ["labeled"]}
            assert set(data["jobs"]) == MANUAL
            options = data["on"]["workflow_dispatch"]["inputs"]["suite"]["options"]
            assert set(options) == set(lots.SUITES)
            continue
        # Without types, labels do not repeat the merge gates.
        assert data["on"] == dict.fromkeys(
            ("push", "pull_request", "workflow_dispatch")
        )
        for name, job in data["jobs"].items():
            condition = job.get("if")
            assert condition in {None, "github.event_name != 'push'"}
            found[path.name, name] = condition is None
    assert found == GATES


def test_production_workflow_is_disarmed():
    data = load(ROOT / ".github/workflows" / PRODUCTION)
    assert set(data) == {"name", "on", "permissions", "concurrency", "jobs"}
    inputs = data["on"]["workflow_dispatch"]["inputs"]
    assert set(inputs) == {
        "release_commit",
        "image_digest",
        "manifest_sha256",
        "confirmation",
    }
    for field in inputs.values():
        assert set(field) == {"description", "type", "required"}
        assert field["type"] == "string" and field["required"] is True
    assert set(data["jobs"]) == {"refuse"}
    job = data["jobs"]["refuse"]
    assert set(job) == {"if", "runs-on", "timeout-minutes", "steps"}
    assert (
        job["if"]
        == "github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/main'"
    )
    (step,) = job["steps"]
    assert set(step) == {"name", "shell", "env", "run"}
    assert step["shell"] == "bash"
    assert step["env"] == {
        field.upper(): "${{ inputs." + field + " }}" for field in inputs
    }
    # Keep the authorization job restricted to shell tests and a terminal refusal.
    assert (
        step["run"]
        == """\
if [[ $GITHUB_REF != refs/heads/main || ! $RELEASE_COMMIT =~ ^[a-f0-9]{40}$ ||
      $RELEASE_COMMIT != "$GITHUB_SHA" || ! $IMAGE_DIGEST =~ ^sha256:[a-f0-9]{64}$ ||
      ! $MANIFEST_SHA256 =~ ^[a-f0-9]{64}$ ]]; then
  echo 'Refused: invalid release identity or branch.' >&2
  exit 1
fi
if [[ $CONFIRMATION != "DEPLOY PRODUCTION $RELEASE_COMMIT $IMAGE_DIGEST $MANIFEST_SHA256" ]]; then
  echo 'Refused: literal production authorization required.' >&2
  exit 1
fi
echo 'Refused: production deploy has no configured destination. Phase 4 authorization required.' >&2
exit 1
"""
    )


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({}, "no configured destination"),
        ({"CONFIRMATION": "deploy production"}, "literal production authorization"),
        ({"GITHUB_REF": "refs/tags/main"}, "invalid release identity or branch"),
        ({"GITHUB_SHA": "b" * 40}, "invalid release identity or branch"),
        ({"IMAGE_DIGEST": "latest"}, "invalid release identity or branch"),
        ({"MANIFEST_SHA256": "x" * 64}, "invalid release identity or branch"),
    ],
)
def test_production_authorization_always_refuses(changes, message):
    commit, digest, manifest = "a" * 40, "sha256:" + "b" * 64, "c" * 64
    (step,) = steps(load(ROOT / ".github/workflows" / PRODUCTION))
    result = subprocess.run(
        ["bash", "-euo", "pipefail", "-c", step["run"]],
        env={
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_SHA": commit,
            "RELEASE_COMMIT": commit,
            "IMAGE_DIGEST": digest,
            "MANIFEST_SHA256": manifest,
            "CONFIRMATION": f"DEPLOY PRODUCTION {commit} {digest} {manifest}",
        }
        | changes,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1 and message in result.stderr and not result.stdout


def evaluate(expression, context):
    """Evaluate the subset of GitHub expressions that these workflows use."""

    def lookup(match):
        value = context
        for part in match[0].split("."):
            value = value.get(part, "") if isinstance(value, dict) else ""
        return repr(value)

    text = str(expression).strip()
    if text.startswith("${{") and text.endswith("}}"):
        text = text[3:-2]
    text = re.sub(r"\b(?:github|inputs|needs)(?:\.\w+)+", lookup, text)
    text = text.replace("&&", " and ").replace("||", " or ")
    text = re.sub(r"!(?!=)", " not ", text)
    functions = {
        "contains": lambda values, item: item in values,
        "fromJSON": consolidate.json.loads,
        "cancelled": lambda: False,
    }
    return eval(" ".join(text.split()), {"__builtins__": {}}, functions)


def simulate(name, event, action=None, label=None, suite=""):
    """Return the jobs that run for an event, and the concurrency group."""
    data = load(ROOT / ".github/workflows" / name)
    if event not in data["on"]:
        return set(), None
    if event == "pull_request":
        types = (data["on"][event] or {}).get(
            "types", ["opened", "synchronize", "reopened"]
        )
        if action not in types:
            return set(), None
    payload = {"label": {"name": label}} if label else {}
    if event == "pull_request":
        payload["pull_request"] = {"number": 23}
    ref = "refs/heads/feature" if event == "push" else "refs/pull/23/merge"
    github = {"event_name": event, "event": payload, "run_id": 777, "ref": ref}
    context = {"github": github, "inputs": {"suite": suite}}
    running, outputs = set(), {}
    for job_name, job in data["jobs"].items():
        needs = (
            [job["needs"]] if isinstance(job.get("needs"), str) else job.get("needs")
        )
        condition = str(job.get("if", "True"))
        ready = set(needs or ()) <= running or "cancelled()" in condition
        # A job sees only the outputs of the jobs it declares.
        known = {key: outputs[key] for key in needs or () if key in outputs}
        if ready and evaluate(condition, context | {"needs": known}):
            running.add(job_name)
        if job_name == "plan" and "plan" in running:
            select = next(step for step in job["steps"] if step.get("id") == "select")
            chosen = evaluate(select["env"]["SUITE"], context)
            outputs["plan"] = {"outputs": {"suite": chosen}}
    group = re.sub(
        r"\$\{\{.*?\}\}",
        lambda match: str(evaluate(match[0], context)),
        data["concurrency"]["group"].replace("github.workflow", "'w'"),
    )
    return running, group


ALL_LOTS = {"plan", "lot", "consolidate"}


@pytest.mark.parametrize(
    "event, jobs",
    [
        ({"event": "pull_request", "action": "labeled", "label": LABEL}, MANUAL),
        (
            {"event": "pull_request", "action": "labeled", "label": DEPLOY_LABEL},
            {"plan"} | DEPLOY_QUALIFICATION,
        ),
        (
            {"event": "pull_request", "action": "unlabeled", "label": DEPLOY_LABEL},
            set(),
        ),
        ({"event": "pull_request", "action": "labeled", "label": "bug"}, set()),
        ({"event": "pull_request", "action": "labeled", "label": LABEL + "-2"}, set()),
        ({"event": "pull_request", "action": "unlabeled", "label": LABEL}, set()),
        ({"event": "pull_request", "action": "opened"}, set()),
        ({"event": "pull_request", "action": "synchronize"}, set()),
        ({"event": "pull_request", "action": "reopened"}, set()),
        ({"event": "push"}, set()),
        ({"event": "schedule"}, set()),
        ({"event": "workflow_dispatch", "suite": "all"}, MANUAL),
        ({"event": "workflow_dispatch", "suite": "global"}, ALL_LOTS),
        ({"event": "workflow_dispatch", "suite": "ef03"}, {"plan", "lot"}),
        ({"event": "workflow_dispatch", "suite": "browser"}, {"plan", "browser"}),
        ({"event": "workflow_dispatch", "suite": "valkey"}, {"plan", "valkey"}),
        (
            {"event": "workflow_dispatch", "suite": "deploy"},
            {"plan"} | DEPLOY_QUALIFICATION,
        ),
    ],
)
def test_only_an_explicit_request_starts_the_qualification(event, jobs):
    assert simulate("qualification.yml", **event)[0] == jobs


def test_an_unrelated_label_cannot_cancel_a_qualification():
    def group(**event):
        return simulate("qualification.yml", **event)[1]

    wanted = group(event="pull_request", action="labeled", label=LABEL)
    assert wanted == "w-pull_request-23"
    assert group(event="pull_request", action="labeled", label=DEPLOY_LABEL) != wanted
    assert group(event="pull_request", action="labeled", label="bug").endswith("-777")
    assert group(event="workflow_dispatch", suite="all") == "w-workflow_dispatch-777"


@pytest.mark.parametrize("name", sorted({name for name, _ in GATES}))
def test_merge_gates_ignore_labels_and_follow_updates(name):
    jobs = {job for workflow, job in GATES if workflow == name}
    on_push = {job for job in jobs if GATES[name, job]}
    assert simulate(name, "pull_request", "labeled", LABEL)[0] == set()
    for action in ("opened", "synchronize", "reopened"):
        assert simulate(name, "pull_request", action)[0] == jobs
    assert simulate(name, "push")[0] == on_push
    assert simulate(name, "workflow_dispatch")[0] == jobs


def test_every_qualification_job_identifies_its_reference():
    for job in load(ROOT / ".github/workflows/qualification.yml")["jobs"].values():
        assert job["steps"][0]["with"] == {
            "fetch-depth": 0,
            "persist-credentials": False,
        }
        assert "tools/ci/reference.py" in job["steps"][1]["run"]


def test_deploy_qualification_requires_the_shared_candidate_and_interruption_gates():
    jobs = load(ROOT / ".github/workflows/qualification.yml")["jobs"]
    deploy = jobs["deploy"]
    assert set(deploy["needs"]) == {"plan", "deploy-artifact", "deploy-interruptions"}
    assert deploy["strategy"]["matrix"] == {"scenario": ["A", "B", "C"]}
    download = deploy["steps"][2]
    upload = jobs["deploy-artifact"]["steps"][-1]
    assert (
        download["with"]["name"] == upload["with"]["name"] == "unpublished-deploy-oci"
    )
    assert "CLARUS_C7_IMPORT=" in deploy["steps"][3]["run"]
    assert "tools/ci/deploy.sh artifacts" in jobs["deploy-artifact"]["steps"][2]["run"]
    interruptions = jobs["deploy-interruptions"]
    assert interruptions["strategy"]["matrix"] == {
        "group": ["interruptions", "recover-api", "recover-docker", "guard-ingress"]
    }
    assert 'deployment-host.py clarus:ci "$GROUP"' in interruptions["steps"][2]["run"]


@pytest.fixture
def pull_request(tmp_path, monkeypatch):
    """A synthetic repository checked out at the merge of a PR into its base."""
    repository = tmp_path / "repository"
    repository.mkdir()
    monkeypatch.chdir(repository)

    def git(*args):
        identity = ("-c", "user.name=ci", "-c", "user.email=ci@example.invalid")
        command = ["git", *identity, "-c", "commit.gpgsign=false", *args]
        return subprocess.check_output(command, text=True, stderr=subprocess.STDOUT)

    def commit(message):
        git("commit", "--allow-empty", "-m", message)
        return git("rev-parse", "HEAD").strip()

    git("init", "-b", "main")
    old_base = commit("old base")
    git("checkout", "-b", "feature")
    head = commit("head")
    git("checkout", "main")
    base = commit("newer base")
    git("merge", "--no-ff", "-m", "integration", "feature")
    merge = git("rev-parse", "HEAD").strip()
    event = {
        "label": {"name": LABEL},
        "pull_request": {
            "number": 23,
            "head": {"sha": head},
            "base": {"sha": old_base, "ref": "main"},
        },
    }
    path = tmp_path / "event.json"
    path.write_text(consolidate.json.dumps(event))
    env = {
        "GITHUB_EVENT_NAME": "pull_request",
        "GITHUB_REF": "refs/pull/23/merge",
        "GITHUB_SHA": merge,
        "GITHUB_EVENT_PATH": str(path),
        "GITHUB_RUN_ID": "777",
        "GITHUB_RUN_ATTEMPT": "1",
    }
    return git, env, {"head": head, "base": base, "old_base": old_base, "merge": merge}


def test_reference_distinguishes_head_base_and_integration(pull_request):
    _, env, commits = pull_request
    found = reference.reference(env)
    assert found["tested_commit"] == commits["merge"] != commits["head"]
    assert found["pr_head"] == commits["head"] and found["label"] == LABEL
    assert found["base_merged"] == commits["base"]
    assert found["base_in_event"] == commits["old_base"]


def test_reference_refuses_another_checkout(pull_request):
    git, env, commits = pull_request
    git("checkout", "feature")
    with pytest.raises(SystemExit, match="not the event commit"):
        reference.reference(env)
    with pytest.raises(SystemExit, match="does not merge the PR head"):
        reference.reference(env | {"GITHUB_SHA": commits["head"]})


def test_ci_python_matches_the_runtime_image():
    base = re.search(r"^FROM python:([\d.]+)-", (ROOT / "Dockerfile").read_text())
    assert base[1] == "3.13.18"


def lock(name):
    pins, current = {}, None
    for line in (ROOT / name).read_text("utf-8").splitlines():
        if match := re.match(r"([A-Za-z0-9._-]+)(?:\[.*?\])?==([^\s\\;]+)", line):
            current = pins.setdefault(match[1].lower(), (match[2], set()))
        elif match := re.search(r"--hash=sha256:([0-9a-f]{64})", line):
            current[1].add(match[1])
        else:
            assert not line.strip() or line.lstrip().startswith("#"), line
    return pins


@pytest.mark.parametrize(
    "name, inputs, drift",
    [
        ("requirements-dev.lock", ["requirements-dev.txt"], RUNTIME_DRIFT),
        (
            "requirements-p5-test.lock",
            ["requirements-dev.txt", "requirements-p5-test.txt"],
            P5_DRIFT,
        ),
    ],
)
def test_development_locks_are_hashed_and_follow_the_runtime_lock(name, inputs, drift):
    pins, runtime = lock(name), lock("requirements.lock")
    assert all(hashes for _, hashes in pins.values())
    for source in inputs:
        for line in (ROOT / source).read_text("utf-8").splitlines():
            if match := re.match(r"([A-Za-z0-9._-]+)(?:\[.*?\])?==(\S+)", line):
                assert pins[match[1].lower()][0] == match[2]
    assert set(runtime) <= set(pins)
    assert {key for key in runtime if pins[key] != runtime[key]} == drift
    # The EF03 scorer refuses the startup file that setuptools installs.
    assert (
        ("setuptools" in pins) == ("moto" in pins) == (name != inputs[0][:-3] + "lock")
    )


def test_every_test_file_belongs_to_exactly_one_lot():
    names = {path.name for path in (ROOT / lots.TESTS).glob("test_*.py")}
    assert set(lots.SECONDS) | set(lots.SPECIALIZED) <= names
    divided = lots.partition(sorted(names))
    assigned = [path for files in divided.values() for path in files]
    assert len(assigned) == len(set(assigned)) == len(names)
    assert set(divided) == set(lots.SUITES["global"]) and all(divided.values())
    assert isinstance(lots.DESELECTED, tuple) and len(lots.DESELECTED) == 1
    name, _, test = lots.DESELECTED[0].partition("::")
    assert f"def {test}(" in (ROOT / name).read_text("utf-8")
    # No other collectable name exists, so the lots cover the whole suite.
    assert not [*(ROOT / lots.TESTS).glob("*_test.py")]


def record(root, lot, *rows, exit_code=0):
    directory = root / lot
    directory.mkdir()
    encode = consolidate.json.dumps
    names = [encode(row[0]) for row in rows]
    (directory / "selected.jsonl").write_text("\n".join(names))
    (directory / "finish.jsonl").write_text(encode({"exit": exit_code}))
    results = [
        encode({"id": row[0], "outcome": row[1], "reason": row[2] if row[2:] else None})
        for row in rows
        if row[1:]
    ]
    (directory / "results.jsonl").write_text("\n".join(results))


WINDOWS = "backend/tests/test_evaluation_phase_ef03.py::w"


def test_consolidation_accepts_a_complete_run(tmp_path):
    record(tmp_path, "ef03", (WINDOWS, "skipped", "Skipped: Windows WMI fallback only"))
    record(tmp_path, "f07", ("t.py::a", "passed"))
    record(tmp_path, "postgres", ("t.py::ignored", "failed"))
    counts, problems = consolidate.consolidate(
        tmp_path, ["t.py::a", WINDOWS], ("ef03", "f07")
    )
    assert problems == [] and counts == {"ef03": {"skipped": 1}, "f07": {"passed": 1}}


@pytest.mark.parametrize(
    "rows, exit_code, inventory, message",
    [
        ([("t.py::a", "failed")], 1, ["t.py::a"], "failed: t.py::a"),
        ([("t.py::a",)], 0, ["t.py::a"], "not_reached"),
        ([("t.py::a", "skipped", "Skipped: any")], 0, ["t.py::a"], "unexpected_skip"),
        ([("t.py::a", "passed")], 0, ["t.py::a", "t.py::b"], "not in any lot"),
        ([("t.py::a", "passed")], 0, ["t.py::b"], "not in inventory"),
        ([("t.py::a", "passed")], 2, ["t.py::a"], "did not finish cleanly"),
        ([], 0, None, "no test selected"),
    ],
)
def test_consolidation_refuses_gaps(tmp_path, rows, exit_code, inventory, message):
    record(tmp_path, "f07", *rows, exit_code=exit_code)
    _, problems = consolidate.consolidate(tmp_path, inventory)
    assert any(message in problem for problem in problems)


def test_consolidation_refuses_repeated_tests_and_missing_lots(tmp_path):
    for lot in ("f07", "moto"):
        record(tmp_path, lot, ("t.py::a", "passed"))
    _, problems = consolidate.consolidate(
        tmp_path, ["t.py::a"], ("f07", "moto", "ef03")
    )
    assert "repeated: t.py::a" in problems and "lot without evidence: ef03" in problems


def test_iac_validation_is_mandatory_and_fail_closed():
    data = load(ROOT / ".github/workflows/iac.yml")
    job = data["jobs"]["validate"]
    assert "if" not in job
    install, validate, summary, artifact = job["steps"][1:]
    assert "if" not in install and "if" not in validate
    assert install["run"] == (
        "set -euo pipefail\n"
        'mkdir -p "$RUNNER_TEMP/iac-logs"\n'
        'bash tools/ci/iac-install.sh "$RUNNER_TEMP/iac-tools" 2>&1 | tee "$RUNNER_TEMP/iac-logs/install.log"\n'
    )
    assert validate["run"] == (
        'bash tools/ci/iac.sh "$RUNNER_TEMP/iac-tools" "$RUNNER_TEMP/iac-logs"'
    )
    assert summary["if"] == artifact["if"] == "always()"
    assert artifact["with"]["path"] == "${{ runner.temp }}/iac-logs"
    script = (ROOT / "tools/ci/iac.sh").read_text()
    installer = (ROOT / "tools/ci/iac-install.sh").read_text()
    for source in (script, installer):
        assert "set -euo pipefail" in source
        assert not re.search(r"\|\|\s*(?:true|:|exit 0)\b|set\s+\+e", source)
    required = (
        "run static python3 tools/ci/iac-policy.py",
        "run fmt tofu fmt -check -recursive infra",
        "for environment in production staging; do",
        "init -backend=false -lockfile=readonly -input=false -no-color",
        "validate -no-color",
        "test -no-color",
        'run "$environment-tflint" tflint',
        "run modules-tflint tflint",
        'run effective python3 tools/ci/iac-effective.py "$logs/effective"',
        "run imds python3 tools/ci/iac-imds.py",
        "run disk-images python3 tools/ci/iac-data.py",
        "run disk-loop unshare --mount --propagation private",
        "run disk-loop sudo -n unshare --mount --propagation private",
        'run scanner python3 tools/ci/iac-scan.py "$logs/scanner" --plans "$logs/effective"',
        'run mutations python3 tools/ci/iac-mutations.py "$logs/mutations"',
    )
    assert all(fragment in script for fragment in required)
    assert "env -i" in script and "TF_CLI_CONFIG_FILE=" in script
    assert "AWS_EC2_METADATA_DISABLED=true" in script
    assert "AWS_CONFIG_FILE=/dev/null" in script
    assert "AWS_SHARED_CREDENTIALS_FILE=/dev/null" in script
    scanner = (ROOT / "tools/ci/iac-scan.py").read_text()
    assert all(
        flag in scanner
        for flag in (
            '"--skip-check-update"',
            '"--skip-version-check"',
            '"--disable-telemetry"',
            '"HIGH,CRITICAL"',
            '"--exit-code"',
        )
    )
    assert "raise SystemExit(1 if problems else 0)" in scanner
    assert 'return "$status"' in script
    assert "sha256sum --check --strict" in installer
    assert len(re.findall(r"^  [0-9a-f]{64}$", installer, re.MULTILINE)) == 3


def test_iac_provider_locks_and_backend_are_isolated():
    roots = ROOT / "infra/envs"
    production = roots / "production"
    staging = roots / "staging"
    lock = (production / ".terraform.lock.hcl").read_bytes()
    assert lock == (staging / ".terraform.lock.hcl").read_bytes()
    assert b'version     = "6.75.0"' in lock
    assert re.search(rb'"zh:[0-9a-f]{64}"', lock)
    assert b'"h1:' in lock
    for environment in (production, staging):
        backend = (environment / "backend.tf").read_text()
        assert (
            f'key          = "clarus/{environment.name}/terraform.tfstate"' in backend
        )
        assert "use_lockfile = true" in backend
        assert "encrypt      = true" in backend
        assert "bucket" not in backend
        main = (environment / "main.tf").read_text()
        assert f'environment = "{environment.name}"' in main
        assert "allowed_account_ids = [var.account_id]" in main
        for path in (environment / "tests").glob("*.tftest.hcl"):
            source = path.read_text()
            assert source.count('mock_provider "aws"') == 1
            assert "command = plan" in source
            assert not re.search(r'^\s*provider\s+"|\bproviders\s*=', source, re.M)


def test_iac_production_lifecycle_and_ingress_inventory():
    modules = ROOT / "infra/modules"
    storage = (modules / "storage/main.tf").read_text()
    host = (modules / "host/main.tf").read_text()
    for source, resource in ((storage, "aws_s3_bucket"), (host, "aws_ebs_volume")):
        production = source.split(f'resource "{resource}" "production" {{', 1)[1]
        production = production.split(f'resource "{resource}" "staging" {{', 1)[0]
        assert "prevent_destroy = true" in production
    network = (modules / "network/main.tf").read_text()
    assert set(
        re.findall(r'resource "aws_vpc_security_group_ingress_rule" "([^"]+)"', network)
    ) == {"web", "postgres"}
    all_tf = "\n".join(path.read_text() for path in modules.rglob("*.tf"))
    assert not re.search(
        r'resource "(?:aws_nat_gateway|aws_lb|aws_alb|aws_elb|aws_security_group_rule)"',
        all_tf,
    )
    assert not re.search(
        r'resource "aws_ssm_parameter"|resource "aws_sns_topic_subscription"', all_tf
    )


def iac_tool(name):
    spec = importlib.util.spec_from_file_location(
        name.replace("-", "_"), ROOT / f"tools/ci/{name}.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def iac_plan_of(inventory):
    """Build the plan that the approved inventory describes, without OpenTofu."""
    effective = iac_tool("iac-effective")
    modules, changes = {}, []
    for address, attributes in inventory.resources.items():
        after = {
            name: json.dumps(value) if name in effective.POLICIES else value
            for name, value in attributes.items()
        }
        *path, kind, name = effective.block(address).split(".")
        path = tuple(path[1::2])
        modules.setdefault(path, {})[f"{kind}.{name}"] = {
            "address": f"{kind}.{name}",
            "mode": "managed",
            "type": kind,
            "name": name,
            "expressions": {key: {"references": ["x"]} for key in after},
        }
        changes.append(
            {
                "address": address,
                "mode": "managed",
                "type": kind,
                "change": {"actions": ["create"], "after": after, "after_unknown": {}},
            }
        )
    for address in inventory.dormant:
        *path, kind, name = address.split(".")
        modules[tuple(path[1::2])][f"{kind}.{name}"] = {
            "address": f"{kind}.{name}",
            "mode": "managed",
            "expressions": {},
        }
    root = {"module_calls": {}}
    for path in sorted(modules):
        module = root
        for part in path:
            module = module.setdefault("module_calls", {}).setdefault(
                part, {"module": {}}
            )["module"]
        module["resources"] = list(modules[path].values())
    host = root["module_calls"]["stack"]["module"]["module_calls"]["host"]["module"]
    host["resources"].append(
        {
            "address": "data.aws_ami.selected",
            "mode": "data",
            "expressions": inventory.data[
                "module.stack.module.host.data.aws_ami.selected"
            ],
        }
    )
    providers = {
        name: {"expressions": item} for name, item in effective.PROVIDERS.items()
    }
    return {
        "configuration": {"provider_config": providers, "root_module": root},
        "resource_changes": changes,
    }


STORAGE = "module.stack.module.storage."
BACKUP_ROLE = STORAGE + "aws_iam_role.backup"
OPEN = {"Effect": "Allow", "Action": "sts:AssumeRole", "Principal": {"AWS": "*"}}


def reordered(value):
    """The same policy, with another order, labels and scalar form."""
    value = json.loads(value)
    for statement in value["Statement"]:
        statement["Sid"] = "Other"
        for name in ("Action", "Resource"):
            if isinstance(statement.get(name), list):
                statement[name].reverse()
            elif name in statement:
                statement[name] = [statement[name]]
    value["Statement"].reverse()
    return json.dumps(value, indent=1)


def test_iac_inventory_is_complete_and_separates_environments():
    from iac_inventory import Inventory

    inventories = [Inventory(name) for name in ("production", "staging")]
    for inventory in inventories:
        assert len(inventory.resources) == 63
        assert iac_tool("iac-effective").check(iac_plan_of(inventory), inventory) == []
        assert set(inventory.links) <= set(inventory.resources)
        values = [v for link in inventory.links.values() for v in link.values()]
        assert len(values) == len(set(values))
    production, staging = inventories
    assert iac_tool("iac-effective").check(iac_plan_of(staging), production)
    other = "clarus-staging"
    assert other not in json.dumps(production.resources)


def test_iac_policy_comparison_ignores_only_what_has_no_meaning():
    from iac_inventory import Inventory

    effective = iac_tool("iac-effective")
    inventory = Inventory("production")
    plan = iac_plan_of(inventory)
    compared = 0
    for item in plan["resource_changes"]:
        for name in effective.POLICIES & set(item["change"]["after"]):
            after = item["change"]["after"]
            after[name] = reordered(after[name])
            compared += 1
    assert compared == 9
    assert effective.check(plan, inventory) == []


@pytest.mark.parametrize(
    "change",
    [
        lambda policy: policy["Statement"].append(OPEN),
        lambda policy: policy["Statement"].insert(0, OPEN),
        lambda policy: policy["Statement"].append(policy["Statement"][0]),
        lambda policy: policy["Statement"].clear(),
        lambda policy: policy["Statement"][0].pop("Condition"),
        lambda policy: policy["Statement"][0].update(Effect="Deny"),
        lambda policy: policy["Statement"][0].update(Action="sts:*"),
        lambda policy: policy["Statement"][0].update(Principal="*"),
        lambda policy: policy["Statement"][0].update(
            NotPrincipal=policy["Statement"][0].pop("Principal")
        ),
        lambda policy: policy["Statement"][0]["Principal"].update(Service="x"),
        lambda policy: policy["Statement"][0].update(
            Condition={"ArnLike": policy["Statement"][0]["Condition"]["ArnEquals"]}
        ),
        lambda policy: policy.update(Version="2008-10-17"),
        lambda policy: policy.update(Extra=True),
    ],
)
def test_iac_every_policy_difference_is_refused(change):
    from iac_inventory import Inventory

    inventory = Inventory("staging")
    plan = iac_plan_of(inventory)
    item = next(i for i in plan["resource_changes"] if i["address"] == BACKUP_ROLE)
    policy = json.loads(item["change"]["after"]["assume_role_policy"])
    change(policy)
    item["change"]["after"]["assume_role_policy"] = json.dumps(policy)
    problems = iac_tool("iac-effective").check(plan, inventory)
    assert problems == [
        ("IDENTITY_MISMATCH", f"{BACKUP_ROLE}: assume_role_policy differs")
    ]


def iac_defect(plan, name):
    """Apply one structural defect to the plan of the approved inventory."""
    changes = plan["resource_changes"]
    role = next(item for item in changes if item["address"] == BACKUP_ROLE)
    change = role["change"]
    if name == "duplicated":
        changes.append(role)
    elif name == "missing":
        changes.remove(role)
    elif name == "indexed":
        changes.append(
            {**role, "address": BACKUP_ROLE.replace("storage", "storage[0]")}
        )
    elif name == "unusual key":
        address = BACKUP_ROLE.replace("storage", 'storage["a].b"]')
        changes.append({**role, "address": address})
    elif name == "unknown type":
        address = "module.stack.aws_future_service.x"
        changes.append({**role, "address": address, "type": "aws_future_service"})
    elif name == "unknown mode":
        changes.append({**role, "mode": "other"})
    elif name == "unknown action":
        change["actions"] = ["no-op"]
    elif name == "unknown value":
        change["after_unknown"] = {"assume_role_policy": True}
    elif name == "no values":
        change["after"] = None
    elif name == "invalid policy":
        change["after"]["assume_role_policy"] = "{"
    elif name == "repeated policy key":
        change["after"]["assume_role_policy"] = '{"Statement": [], "Statement": []}'
    elif name == "attribute absent":
        change["after"].pop("name")
    elif name == "hidden block":
        change["after"]["inline_policy"] = [{"name": "x"}]
    elif name == "no resources":
        plan.pop("resource_changes")
    elif name == "no configuration":
        plan["configuration"] = {}


@pytest.mark.parametrize(
    ("defect", "code"),
    [
        ("duplicated", "DUPLICATE_RESOURCE"),
        ("missing", "MISSING_RESOURCE"),
        ("indexed", "UNAPPROVED_RESOURCE"),
        ("unusual key", "UNAPPROVED_RESOURCE"),
        ("unknown type", "UNAPPROVED_RESOURCE"),
        ("unknown mode", "UNKNOWN_STRUCTURE"),
        ("unknown action", "UNKNOWN_STRUCTURE"),
        ("unknown value", "UNKNOWN_VALUE"),
        ("no values", "UNKNOWN_STRUCTURE"),
        ("invalid policy", "UNKNOWN_STRUCTURE"),
        ("repeated policy key", "UNKNOWN_STRUCTURE"),
        ("attribute absent", "IDENTITY_MISMATCH"),
        ("hidden block", "UNDECLARED_VALUE"),
        ("no resources", "UNKNOWN_STRUCTURE"),
        ("no configuration", "UNKNOWN_STRUCTURE"),
    ],
)
def test_iac_structural_defects_have_a_diagnostic(defect, code):
    from iac_inventory import Inventory

    inventory = Inventory("production")
    plan = iac_plan_of(inventory)
    iac_defect(plan, defect)
    problems = iac_tool("iac-effective").check(plan, inventory)
    assert {found for found, _ in problems} == {code}


IAC_HTTPS = (
    "modules/network/main.tf",
    "module.stack.module.network.aws_vpc_security_group_egress_rule.https",
)
IAC_SSE = (
    "modules/storage/main.tf",
    "module.stack.module.storage"
    ".aws_s3_bucket_server_side_encryption_configuration.private",
)


def test_iac_exceptions_are_exactly_the_approved_ones():
    """A new or wider exception needs a coordination decision and this test."""
    scan = iac_tool("iac-scan")
    entries, problems = scan.load_exceptions(ROOT / "infra/scanner-exceptions.json")
    assert problems == []
    assert {
        (e["environment"], e["rule"], e["severity"], e["file"], e["resource"])
        + (e["occurrences"], e["decision"])
        for e in entries
    } == {
        (environment, rule, severity, *where, 1, decision)
        for environment in ("production", "staging")
        for rule, severity, where, decision in (
            ("AWS-0104", "CRITICAL", IAC_HTTPS, "D-F3B-R02"),
            ("AWS-0132", "HIGH", IAC_SSE, "D-F3B-R04"),
        )
    }
    assert len(entries) == 4
    for entry in entries:
        declared = entry["configuration"]["declared"]
        if entry["rule"] == "AWS-0104":
            assert (declared["ip_protocol"], declared["cidr_ipv4"]) == (
                "tcp",
                "0.0.0.0/0",
            )
            assert declared["from_port"] == declared["to_port"] == 443
        else:
            assert "AES256" in str(declared["rule"])


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({}, None),
        ({"rule": "AWS-0107"}, "UNAUTHORIZED_FINDING"),
        ({"severity": "HIGH"}, "UNAUTHORIZED_FINDING"),
        ({"resource": IAC_HTTPS[1] + "2"}, "UNAUTHORIZED_FINDING"),
        ({"resource": "unknown"}, "UNAUTHORIZED_FINDING"),
        ("repeated", "CHANGED_EXCEPTION"),
        ("absent", "STALE_EXCEPTION"),
        ("port", "CHANGED_EXCEPTION"),
        ("instance", "CHANGED_EXCEPTION"),
    ],
)
def test_iac_exception_never_covers_another_finding(monkeypatch, change, code):
    scan = iac_tool("iac-scan")
    entries, _ = scan.load_exceptions(ROOT / "infra/scanner-exceptions.json")
    entry = next(e for e in entries if e["id"] == "EX-PROD-HTTPS-EGRESS")
    finding = {name: entry[name] for name in scan.KEY}
    findings = [finding]
    declared = dict(entry["configuration"]["declared"])
    names = list(entry["configuration"]["instances"])
    if isinstance(change, dict):
        finding.update(change)
    elif change == "repeated":
        findings.append(finding)
    elif change == "absent":
        findings.clear()
    elif change == "port":
        declared["to_port"] = 65535
    elif change == "instance":
        names.append(names[0] + "[1]")
    monkeypatch.setattr(scan, "declared", lambda plan: {entry["resource"]: declared})
    monkeypatch.setattr(scan, "instances", lambda plan, address: names)
    accepted, problems = scan.reconcile("production", findings, [entry], None)
    assert ({c for c, _ in problems} >= {code}) if code else not problems
    assert bool(accepted) is (code is None)
    # The same exception is worthless in the other environment.
    finding["environment"] = "staging"
    accepted, problems = scan.reconcile("staging", [finding], [entry], None)
    assert not accepted and [c for c, _ in problems] == ["UNAUTHORIZED_FINDING"]


@pytest.mark.parametrize(
    "change",
    [
        {"resource": "*"},
        {"resource": ""},
        {"environment": "*"},
        {"decision": " "},
        {"residual_risk": None},
        {"reassessment": ""},
        {"occurrences": 0},
        {"occurrences": True},
        {"configuration": {}},
        {"configuration": {"instances": [], "declared": {}}},
        {"note": "extra"},
    ],
)
def test_iac_incomplete_exception_is_refused(tmp_path, change):
    scan = iac_tool("iac-scan")
    register = json.loads((ROOT / "infra/scanner-exceptions.json").read_text())
    entry = {**register["exceptions"][0], **change}
    path = tmp_path / "register.json"
    path.write_text(json.dumps({"exceptions": [entry]}))
    accepted, problems = scan.load_exceptions(path)
    assert not accepted and [code for code, _ in problems] == ["INVALID_EXCEPTION"]


@pytest.mark.parametrize(
    ("name", "text", "code"),
    [
        ("modules/a/main.tf", "#trivy:ignore:AWS-0104\n", "SUPPRESSION"),
        ("modules/a/main.tf", "# tfsec:ignore:*\n", "SUPPRESSION"),
        ("modules/a/main.tf", "# tflint-ignore: all\n", "SUPPRESSION"),
        ("modules/a/main.tf", "# checkov:skip=CKV_1\n", "SUPPRESSION"),
        (".trivyignore", "AWS-0104\n", "UNEXPECTED_FILE"),
        ("trivy.yaml", "exit-code: 0\n", "UNEXPECTED_FILE"),
        ("modules/a/main.tofu", "", "UNEXPECTED_FILE"),
        ("modules/a/main.tf.json", "{}", "UNEXPECTED_FILE"),
        ("modules/a/override.tf", "", "UNEXPECTED_FILE"),
        ("modules/a/x_override.tf", "", "UNEXPECTED_FILE"),
        ("modules/a/main.tf", "# 099720109477\n", "ACCOUNT_ID"),
        ("modules/a/main.tf", 'provisioner "local-exec" {\n', "PROVISIONER"),
        ("modules/a/main.tf", "{ provisioner file {\n", "PROVISIONER"),
        ("modules/a/main.tf", '  dynamic "route" {\n', "UNVERIFIABLE_BLOCK"),
        ("modules/a/main.tf", "  ignore_changes = all\n", "UNVERIFIABLE_BLOCK"),
        (
            "modules/a/main.tf",
            "  ignore_changes /* comment */ = all\n",
            "UNVERIFIABLE_BLOCK",
        ),
        (
            "modules/a/main.tf",
            "  ignore_changes # comment\n = all\n",
            "UNVERIFIABLE_BLOCK",
        ),
        (
            "modules/a/main.tf",
            "  ignore_changes // comment\n = all\n",
            "UNVERIFIABLE_BLOCK",
        ),
        ("modules/a/main.tf", "import {\n", "UNVERIFIABLE_BLOCK"),
        ("modules/a/main.tf", "removed {\n", "UNVERIFIABLE_BLOCK"),
    ],
)
def test_iac_scanner_cannot_be_silenced(tmp_path, name, text, code):
    policy = iac_tool("iac-policy")
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    assert (name, code) in policy.scan(tmp_path, [path])


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ('dynamic "route" /* c */ { for_each = [] }', "UNVERIFIABLE_BLOCK"),
        ('dynamic/* c */"route" { for_each = [] }', "UNVERIFIABLE_BLOCK"),
        ('dynamic "route" /* multi\nline */ { for_each = [] }', "UNVERIFIABLE_BLOCK"),
        ("removed /* c */ { from = module.old }", "UNVERIFIABLE_BLOCK"),
        ("moved/**/ { from = module.old }", "UNVERIFIABLE_BLOCK"),
        ("/* c */ import { to = aws_s3_bucket.x }", "UNVERIFIABLE_BLOCK"),
        ('provisioner /* c */ "local-exec" { command = "true" }', "PROVISIONER"),
        ('provisioner "local-exec" /* c */ { command = "true" }', "PROVISIONER"),
        ("lifecycle { ignore_changes /* c */ = [route] }", "UNVERIFIABLE_BLOCK"),
        ('locals { value = { ignore_changes = "ordinary object key" } }', None),
        (
            '# dynamic "route" {\n/* removed { moved { */\nlocals { value = "ignore_changes = all" }',
            None,
        ),
        (
            'locals {\n value = "before ${join(",", ["dynamic {", "removed {"])} after"\n}',
            None,
        ),
        (
            'locals {\n value = <<-EOF\n dynamic "route" {\n removed {\n ignore_changes = all\n EOF\n}',
            None,
        ),
        (
            'locals {\n value = <<EOF\n ${join(",", ["moved {", "removed {"])}\nEOF\n}\nmoved /* c */ { from = module.old }',
            "UNVERIFIABLE_BLOCK",
        ),
        (
            'locals {\n value = "$${ignore_changes = all} %%{ moved {"\n}\nremoved /* c */ { from = module.old }',
            "UNVERIFIABLE_BLOCK",
        ),
        (
            "locals {\n value = <<EOF\n moved {\n  EOF  \n}\nremoved /* c */ { from = module.old }",
            "UNVERIFIABLE_BLOCK",
        ),
    ],
)
def test_iac_hcl_structure_ignores_template_text_but_refuses_blocks(
    tmp_path, body, code
):
    policy = iac_tool("iac-policy")
    path = tmp_path / "main.tf"
    path.write_text(body)
    problems = policy.scan(tmp_path, [path])
    assert problems == ([] if code is None else [("main.tf", code)])


def test_iac_lint_configuration_and_defaults_are_pinned():
    assert (ROOT / "infra/.tflint.hcl").read_text() == (
        'config {\n  call_module_type = "local"\n}\n\n'
        'plugin "terraform" {\n  enabled = true\n  preset  = "recommended"\n}\n'
    )
    for environment in ("production", "staging"):
        source = (ROOT / f"infra/envs/{environment}/variables.tf").read_text()
        block = source.split('variable "smtp_egress" {', 1)[1].split("\n}\n", 1)[0]
        assert block.rstrip().endswith("default = null")
