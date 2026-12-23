"""Reject local artifacts and common secret-bearing IaC constructs without logging values."""

import argparse
import hashlib
import re
import subprocess
from pathlib import Path

from iac_inventory import BOOT_FILES

ROOT = Path(__file__).resolve().parents[2]

RULES = {
    "SECRET_VARIABLE": re.compile(
        r'\bvariable\s+"[^"]*(?:password|passwd|secret|token|access_key|private_key|credential)[^"]*"',
        re.IGNORECASE,
    ),
    "SECRET_ASSIGNMENT": re.compile(
        r"^\s*(?:password|passwd|secret_string|secret_binary|access_key|secret_key|session_token|private_key)\s*=",
        re.IGNORECASE | re.MULTILINE,
    ),
    "SECRET_SOURCE": re.compile(
        r'\bdata\s+"(?:aws_secretsmanager_secret_version|aws_ssm_parameter|aws_ssm_parameters_by_path|aws_ssm_parameters)"'
        r'|\bresource\s+"(?:random_password|aws_iam_access_key|aws_secretsmanager_secret_version|tls_private_key)"'
    ),
    "AWS_KEY": re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
    "PRIVATE_KEY": re.compile(r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----"),
    "ACCOUNT_ID": re.compile(r"(?<![0-9A-Za-z])(?:[0-9]{12})(?![0-9A-Za-z])"),
    "SUPPRESSION": re.compile(
        r"\b(?:trivy|tfsec|tflint|checkov|kics|terrascan|semgrep)\s*[-:_]?\s*(?:ignore|skip|disable)|\bnosemgrep\b",
        re.IGNORECASE,
    ),
    # Runs a command on the machine of the operator.
    "PROVISIONER": re.compile(r'\bprovisioner\s+"?[\w-]+"?\s*\{'),
    # A simulated plan does not show these, so their effect could not be compared.
    "UNVERIFIABLE_BLOCK": re.compile(
        r'\bdynamic\s+"?[\w-]+"?\s*\{|\bignore_changes(?:\s|/\*[\s\S]*?\*/|//[^\n]*\n|#[^\n]*\n)*='
        r"|^\s*(?:import|moved|removed)\s*\{",
        re.MULTILINE,
    ),
    "EMAIL": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
}
ARTIFACT = re.compile(
    r"(?:^|/)\.terraform(?:/|$)|\.tfstate(?:\.|$)|\.(?:tfplan|tofuplan|plan)$|\.tfvars(?:\.json)?$"
    r"|\.tfbackend$|(?:^|/)crash(?:\..*)?\.log$"
)
# Only these forms are read by both OpenTofu and the scanner. Alternatives such as
# .tofu, .tf.json or override files could hide configuration from one of them.
ALLOWED = re.compile(
    r"(?:^|/)(?:(?!override\.)(?![^/]*_override\.)[a-z-]+\.tf|[a-z]+\.tftest\.hcl|\.terraform\.lock\.hcl"
    r"|[a-z-]+\.(?:sh|service)|[a-z-]+\.sh\.tftpl)$|^(?:README\.md|\.tflint\.hcl|scanner-exceptions\.json)$"
)
SCANNER_CONFIGURATION = re.compile(
    r"(?:^|/)(?:\.trivyignore[^/]*|trivy[^/]*\.ya?ml|\.tfsec(?:/.*)?|\.checkov\.ya?ml|\.tflint\.hcl)$"
)
CANONICAL = "099720109477"  # Public owner of the Ubuntu images.
CANONICAL_FILES = {
    "modules/host/main.tf",
    "envs/production/tests/host.tftest.hcl",
    "envs/staging/tests/host.tftest.hcl",
}


def scan(infra, files):
    problems = []
    for path in files:
        relative = path.relative_to(infra).as_posix()
        if ARTIFACT.search(relative):
            problems.append((relative, "LOCAL_ARTIFACT"))
            continue
        if (
            path.is_symlink()
            or not path.is_file()
            or not (
                ALLOWED.search(relative)
                or relative
                in {"modules/host/data_volume.py", "modules/host/init_data.py"}
            )
        ):
            problems.append((relative, "UNEXPECTED_FILE"))
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeError:
            problems.append((relative, "NON_TEXT_FILE"))
            continue
        if path.name.endswith(".tftest.hcl"):
            if (
                len(re.findall(r'^mock_provider\s+"aws"\s*\{', content, re.M)) != 1
                or re.search(r'^\s*provider\s+"|\bproviders\s*=', content, re.M)
                or len(re.findall(r'^run\s+"', content, re.M))
                != len(re.findall(r"^\s*command\s*=\s*plan\s*$", content, re.M))
            ):
                problems.append((relative, "UNMOCKED_TEST"))
        for rule, pattern in RULES.items():
            for match in pattern.finditer(content):
                if rule == "ACCOUNT_ID" and (
                    match.group() == "000000000000"
                    or (match.group() == CANONICAL and relative in CANONICAL_FILES)
                ):
                    continue
                problems.append((relative, rule))
                break
    return sorted(set(problems))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--infra", type=Path, default=ROOT / "infra")
    args = parser.parse_args()
    infra = args.infra.resolve()
    if infra == ROOT / "infra":
        listed = subprocess.check_output(
            [
                "git",
                "ls-files",
                "-z",
                "--cached",
                "--others",
                "--exclude-standard",
                "infra",
            ],
            cwd=ROOT,
        )
        files = [ROOT / name.decode() for name in listed.split(b"\0") if name]
    else:
        files = [
            path for path in infra.rglob("*") if path.is_file() or path.is_symlink()
        ]
    if not files:
        parser.error("No infrastructure files found")
    problems = scan(infra, files)
    for name, approved in BOOT_FILES.items():
        path = infra / name
        if (
            not path.is_file()
            or path.is_symlink()
            or hashlib.sha256(path.read_bytes()).hexdigest() != approved
        ):
            problems.append((name, "HOST_BOOT_CONTENT"))
    if infra == ROOT / "infra":
        listed = subprocess.check_output(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=ROOT,
        )
        problems += [
            (name, "SCANNER_CONFIGURATION")
            for name in listed.decode().split("\0")
            if SCANNER_CONFIGURATION.search(name) and name != "infra/.tflint.hcl"
        ]
    for file, rule in problems:
        print(f"{rule}: {file}")
    if problems:
        raise SystemExit(1)
    print(f"IaC static scan passed ({len(set(files))} files).")


if __name__ == "__main__":
    main()
