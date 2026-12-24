"""Produce and read the complete simulated plan of an environment."""

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from iac_inventory import Inventory, inputs

IGNORED = (".terraform", ".tfstate", ".tfplan", ".tfvars", ".tfbackend")
RUN = "effective"
INDEX = re.compile(r'\[(?:"(?:[^"\\]|\\.)*"|\d+)\]')


class PlanError(Exception):
    """The simulation cannot support a verdict. Carries printable problems."""


def fingerprint(infra):
    """Bind a saved plan to the exact configuration that produced it."""
    digest = hashlib.sha256()
    for path in sorted(infra.rglob("*")):
        relative = path.relative_to(infra).as_posix()
        if path.is_file() and not any(part in relative for part in IGNORED):
            digest.update(f"{relative}\0".encode())
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def harness(inventory):
    """Write the only test of the simulation, independent of the versioned ones.

    Each resource that another one refers to receives a unique identifier, so a
    planned value reveals which resource it is really linked to.
    """
    lines = ['mock_provider "aws" {}', "", "variables {"]
    lines += [
        f"  {name} = {json.dumps(value)}"
        for name, value in inputs(inventory.environment).items()
    ]
    lines += ["}", "", "override_data {"]
    lines += ["  target = module.stack.module.host.data.aws_ami.selected"]
    lines += ['  values = { architecture = "x86_64" }', "}"]
    for address, attributes in sorted(inventory.links.items()):
        values = ", ".join(
            f"{name} = {json.dumps(value)}" for name, value in attributes.items()
        )
        lines += ["", "override_resource {", f"  target = {address}"]
        lines += [f"  values = {{ {values} }}", "}"]
    lines += ["", f'run "{RUN}" {{', "  command = plan", "}", ""]
    return "\n".join(lines)


def simulate(infra, environment):
    """Plan the whole root in a disposable copy, never with real access."""
    root = infra / "envs" / environment
    if not (root / ".terraform").is_dir():
        raise PlanError([("PLAN_UNAVAILABLE", "the root is not initialized")])
    with tempfile.TemporaryDirectory(prefix="clarus-iac-plan-") as tmp:
        copy = Path(tmp) / "infra"
        shutil.copytree(infra, copy, ignore=shutil.ignore_patterns(".terraform"))
        target = copy / "envs" / environment
        (target / ".terraform").symlink_to(root / ".terraform")
        shutil.rmtree(target / "tests", ignore_errors=True)
        (target / "tests").mkdir()
        (target / "tests/effective.tftest.hcl").write_text(
            harness(Inventory(environment)), encoding="utf-8"
        )
        result = subprocess.run(
            ["tofu", f"-chdir={target}", "test", "-json", "-verbose"],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
    plans, problems = [], []
    for line in result.stdout.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "test_plan" and event.get("@testrun") == RUN:
            plans.append(event["test_plan"])
        diagnostic = event.get("diagnostic") or {}
        if diagnostic.get("severity") == "error":
            text = f"{diagnostic.get('summary', '')} {diagnostic.get('detail', '')}"
            missing = re.search(r"Resource not found: (\S+)", text)
            if missing:
                problems.append(("MISSING_RESOURCE", missing[1]))
            else:
                problems.append(("PLAN_ERROR", " ".join(text.split())))
    if problems:
        raise PlanError(sorted(set(problems)))
    if result.returncode or len(plans) != 1 or plans[0].get("errored") is not False:
        raise PlanError([("PLAN_UNAVAILABLE", "no complete simulated plan")])
    return {
        "environment": environment,
        "infra_sha256": fingerprint(infra),
        "plan": plans[0],
    }


def block(address):
    """Remove every instance key, of modules and of the resource itself."""
    return INDEX.sub("", address)


def simplify(expression):
    if isinstance(expression, list):
        return [simplify(item) for item in expression]
    if isinstance(expression, dict):
        if "constant_value" in expression:
            return expression["constant_value"]
        if "references" in expression:
            return {"references": expression["references"]}
        return {key: simplify(value) for key, value in expression.items()}
    return expression


def configured(plan):
    """Yield the address and configuration of every block in every module."""

    def walk(module, prefix):
        for item in module.get("resources", []):
            yield prefix + item["address"], item
        for name, call in module.get("module_calls", {}).items():
            yield from walk(call["module"], f"{prefix}module.{name}.")

    return walk(plan["configuration"]["root_module"], "")


def declared(plan):
    """Map each managed block to its declared constants and references."""
    return {
        address: simplify(item.get("expressions", {}))
        for address, item in configured(plan)
        if item["mode"] == "managed"
    }


def instances(plan, address):
    return sorted(
        item["address"]
        for item in plan["resource_changes"]
        if item["mode"] == "managed" and block(item["address"]) == address
    )
