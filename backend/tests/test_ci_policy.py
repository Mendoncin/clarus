"""Static policy of the CI: pins, permissions, triggers, locks and lots."""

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
}
MANUAL = {"plan", "lot", "consolidate", "browser", "valkey"}
LABEL = "qualificacao-completa"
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
    assert data["permissions"] == {"contents": "read"}
    assert "secrets." not in text and "pull_request_target" not in data["on"]
    assert "schedule" not in data["on"]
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
    ],
)
def test_only_an_explicit_request_starts_the_qualification(event, jobs):
    assert simulate("qualification.yml", **event)[0] == jobs


def test_an_unrelated_label_cannot_cancel_a_qualification():
    def group(**event):
        return simulate("qualification.yml", **event)[1]

    wanted = group(event="pull_request", action="labeled", label=LABEL)
    assert wanted == "w-pull_request-23"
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
