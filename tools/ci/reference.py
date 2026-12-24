"""Record which commit a job tests, and refuse a checkout that is not that commit.

On a pull request GitHub tests the merge of the head into the base, not the head
itself. The three are reported apart: head, base and integration commit.
"""

import argparse
import json
import os
import subprocess
from pathlib import Path


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def reference(env):
    tested = git("rev-parse", "HEAD")
    if tested != env["GITHUB_SHA"]:
        raise SystemExit(f"Checkout {tested} is not the event commit")
    found = {
        "event": env["GITHUB_EVENT_NAME"],
        "ref": env["GITHUB_REF"],
        "tested_commit": tested,
        "tested_tree": git("rev-parse", "HEAD^{tree}"),
        "run": f"{env['GITHUB_RUN_ID']}/{env['GITHUB_RUN_ATTEMPT']}",
    }
    event = json.loads(Path(env["GITHUB_EVENT_PATH"]).read_text("utf-8"))
    request = event.get("pull_request")
    if request:
        parents = git("rev-list", "--parents", "-n", "1", "HEAD").split()[1:]
        head = request["head"]["sha"]
        if len(parents) != 2 or parents[1] != head:
            raise SystemExit("The integration commit does not merge the PR head")
        found |= {
            "pull_request": request["number"],
            "pr_head": head,
            "base_branch": request["base"]["ref"],
            # The base that was really merged, which may be newer than the event's.
            "base_merged": parents[0],
            "base_in_event": request["base"]["sha"],
            "label": (event.get("label") or {}).get("name"),
        }
    return found


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    found = reference(os.environ)
    text = "\n".join(f"| {key} | `{value}` |" for key, value in found.items())
    text = f"### Tested reference\n\n| Field | Value |\n|---|---|\n{text}\n"
    print(text)
    if args.output:
        args.output.write_text(json.dumps(found, indent=2), "utf-8")
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
            stream.write(text + "\n")
