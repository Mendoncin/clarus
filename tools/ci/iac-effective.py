"""Compare the complete simulated plan of each root with the approved inventory.

Every managed resource is compared, whatever its type or module, and so is every
attribute that the configuration declares. What is not recognized is refused.
"""

import argparse
import json
from collections import Counter
from pathlib import Path

from iac_inventory import (
    COSMETIC,
    ENVIRONMENTS,
    POLICIES,
    PROVIDERS,
    Delegated,
    Inventory,
)
from iac_plan import PlanError, block, configured, simplify, simulate

ROOT = Path(__file__).resolve().parents[2]
BLOCK_KEYS = {
    "address",
    "mode",
    "type",
    "name",
    "provider_config_key",
    "expressions",
    "schema_version",
    "count_expression",
    "for_each_expression",
    "depends_on",
}
PLAIN = {"constant_value", "references"}
COMPUTED = {"tags_all"}  # The provider merges its default tags here.
LISTS = {"Action", "NotAction", "Resource", "NotResource"}


class Unreadable(ValueError):
    pass


def unique(pairs):
    if len({key for key, _ in pairs}) != len(pairs):
        raise Unreadable("repeated JSON key")
    return dict(pairs)


def ordered(items):
    return sorted(items, key=lambda item: json.dumps(item, sort_keys=True))


def normalize(value):
    """Ignore list order and unset members. Neither carries meaning here."""
    if isinstance(value, dict):
        members = {key: normalize(item) for key, item in value.items()}
        return {key: item for key, item in members.items() if item not in EMPTY}
    if isinstance(value, (list, tuple)):
        members = (normalize(item) for item in value)
        return ordered(item for item in members if item not in EMPTY)
    # JSON does not distinguish 30 from 30.0, but Python equates True and 1.
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


EMPTY = (None, "", [], {})


def many(value):
    return ordered(value if isinstance(value, list) else [value])


def canonical_policy(value):
    """Reduce an IAM policy to its meaning, keeping every statement.

    The order of statements, actions, resources and condition values is irrelevant,
    as is one value written alone or in a list. Sid is only a label. Anything else,
    including an unknown member, stays in the comparison.
    """
    if isinstance(value, str):
        try:
            value = json.loads(value, object_pairs_hook=unique)
        except ValueError as error:
            raise Unreadable(f"policy is not valid JSON: {error}") from None
    if not isinstance(value, dict) or "Statement" not in value:
        raise Unreadable("policy has no statement")
    statements = value["Statement"]
    if isinstance(statements, dict):
        statements = [statements]
    if not isinstance(statements, list) or not all(
        isinstance(item, dict) for item in statements
    ):
        raise Unreadable("policy statements are malformed")
    result = []
    for statement in statements:
        reduced = {}
        for key, member in statement.items():
            if key == "Sid":
                continue
            if key in LISTS:
                member = many(member)
            elif key in {"Principal", "NotPrincipal"} and isinstance(member, dict):
                member = {kind: many(item) for kind, item in member.items()}
            elif key == "Condition" and isinstance(member, dict):
                member = {
                    operator: {name: many(item) for name, item in tests.items()}
                    if isinstance(tests, dict)
                    else tests
                    for operator, tests in member.items()
                }
            reduced[key] = member
        result.append(reduced)
    return {**value, "Statement": ordered(result)}


def project(value, expression):
    """Keep what the configuration declares and drop provider-computed members."""
    if not isinstance(expression, (dict, list)):
        return value
    if isinstance(expression, dict) and expression.keys() & PLAIN:
        return value
    if isinstance(expression, list):
        if not isinstance(value, list):
            value = [value]
        if len(value) != len(expression):
            return value
        return [project(*pair) for pair in zip(value, expression, strict=True)]
    if isinstance(value, list) and len(value) == 1:
        return [project(value[0], expression)]
    if isinstance(value, dict):
        # A declared member that is absent stays visible as a difference.
        return {key: project(value.get(key), item) for key, item in expression.items()}
    return value


def hidden(value, expression, path=""):
    """Find collections planned without a visible declaration.

    OpenTofu omits dynamic blocks from the configuration of a plan, so their
    content would otherwise look like something the provider computed.
    """
    if isinstance(expression, dict) and expression.keys() & PLAIN:
        return []
    if isinstance(value, list) and isinstance(expression, list):
        if len(value) != len(expression):
            return [path]
        return [
            name
            for pair in zip(value, expression, strict=True)
            for name in hidden(*pair, path)
        ]
    if isinstance(value, list) and isinstance(expression, dict) and len(value) == 1:
        return hidden(value[0], expression, path)
    if not isinstance(value, dict) or not isinstance(expression, dict):
        return []
    found = []
    for key, item in value.items():
        name = f"{path}.{key}" if path else key
        if key in expression:
            found += hidden(item, expression[key], name)
        elif isinstance(item, (list, dict)) and item:
            found.append(name)
    return found


def same(left, right):
    """Compare strictly: JSON keeps true and 1 apart, Python does not."""
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


def code_for(kind):
    if kind.startswith("aws_vpc_security_group_"):
        return "RULE_MISMATCH"
    if kind.startswith("aws_iam_"):
        return "IDENTITY_MISMATCH"
    return "ATTRIBUTE_MISMATCH"


def compare(address, change, expressions, approved, counts):
    kind = block(address).split(".")[-2]
    problems = []
    if change.get("actions") != ["create"]:
        problems.append(("UNKNOWN_STRUCTURE", f"{address}: {change.get('actions')}"))
    after = change.get("after")
    if not isinstance(after, dict):
        return [*problems, ("UNKNOWN_STRUCTURE", f"{address}: no planned values")]
    names = set(expressions) - COSMETIC
    if kind in {"aws_security_group", "aws_default_security_group"} and (
        after.get("ingress") or after.get("egress") or names & {"ingress", "egress"}
    ):
        problems.append(("INLINE_RULE", address))
        names -= {"ingress", "egress"}
        after = {**after, "ingress": None, "egress": None}
    problems += [
        ("UNDECLARED_VALUE", f"{address}: {name}")
        for name in hidden(after, expressions)
        if name not in COMPUTED
    ]
    for name in sorted(names | set(approved)):
        label = f"{address}: {name}"
        if name not in approved:
            problems.append((code_for(kind), f"{label} is not approved"))
            continue
        if name not in names:
            problems.append((code_for(kind), f"{label} is not declared"))
            continue
        if (change.get("after_unknown") or {}).get(name):
            problems.append(("UNKNOWN_VALUE", label))
            continue
        expected = approved[name]
        actual = after.get(name)
        if isinstance(expected, Delegated):
            counts["delegated"] += 1
            if not actual:
                problems.append((code_for(kind), f"{label} is empty"))
            continue
        try:
            if name in POLICIES:
                equal = same(canonical_policy(actual), canonical_policy(expected))
            else:
                equal = same(
                    normalize(project(actual, expressions[name])), normalize(expected)
                )
        except Unreadable as error:
            problems.append(("UNKNOWN_STRUCTURE", f"{label}: {error}"))
            continue
        counts["compared"] += 1
        if not equal:
            problems.append((code_for(kind), f"{label} differs"))
    return problems


def check(plan, inventory, counts=None):
    counts = Counter() if counts is None else counts
    problems = []
    if not isinstance(plan.get("resource_changes"), list) or not isinstance(
        plan.get("configuration", {}).get("root_module"), dict
    ):
        return [("UNKNOWN_STRUCTURE", "the plan lacks resources or configuration")]

    blocks = {}
    for address, item in configured(plan):
        unknown = set(item) - BLOCK_KEYS
        if "provisioners" in unknown:
            problems.append(("PROVISIONER", address))
            unknown.remove("provisioners")
        if unknown:
            problems.append(("UNKNOWN_STRUCTURE", f"{address}: {sorted(unknown)}"))
        if item["mode"] == "managed":
            blocks[address] = item.get("expressions", {})
        elif item["mode"] == "data":
            if not same(
                simplify(item.get("expressions", {})), inventory.data.get(address)
            ):
                problems.append(("UNAPPROVED_DATA", address))
        else:
            problems.append(("UNKNOWN_STRUCTURE", f"{address}: mode {item['mode']}"))

    providers = {
        name: simplify(item.get("expressions", {}))
        for name, item in plan["configuration"].get("provider_config", {}).items()
    }
    if not same(providers, PROVIDERS):
        problems.append(("UNAPPROVED_PROVIDER", ", ".join(sorted(providers))))

    managed = []
    for item in plan["resource_changes"]:
        if item.get("mode") == "managed" and not item.get("deposed"):
            managed.append(item)
        elif item.get("mode") != "data":
            problems.append(("UNKNOWN_STRUCTURE", str(item.get("address"))))
    seen = Counter(item["address"] for item in managed)
    problems += [("DUPLICATE_RESOURCE", name) for name, n in seen.items() if n > 1]
    problems += [
        ("UNAPPROVED_RESOURCE", name)
        for name in seen
        if name not in inventory.resources
    ]
    problems += [
        ("MISSING_RESOURCE", name) for name in inventory.resources if name not in seen
    ]
    # A block without instances could still create resources with other inputs.
    active = {block(name) for name in seen}
    approved = {block(name) for name in inventory.resources} | inventory.dormant
    problems += [
        ("UNAPPROVED_BLOCK", name) for name in blocks if name not in active | approved
    ]
    problems += [
        ("MISSING_BLOCK", name) for name in inventory.dormant if name not in blocks
    ]
    for item in managed:
        address = item["address"]
        if address not in inventory.resources:
            continue
        if block(address) not in blocks:
            problems.append(("UNKNOWN_STRUCTURE", f"{address}: no configuration"))
            continue
        counts["resources"] += 1
        problems += compare(
            address,
            item["change"],
            blocks[block(address)],
            inventory.resources[address],
            counts,
        )
    return sorted(set(problems))


def summarize(plan, inventory):
    """Print the effective network rules of the plan, whatever their status."""
    names = {
        attributes["id"]: address.split(".")[-1]
        for address, attributes in inventory.links.items()
        if ".aws_security_group." in address
    }
    lines = []
    for item in plan["resource_changes"]:
        if not item["type"].startswith("aws_vpc_security_group_"):
            continue
        after = item["change"]["after"]
        peer = (
            after.get("cidr_ipv4")
            or after.get("cidr_ipv6")
            or after.get("prefix_list_id")
            or f"group {names.get(after.get('referenced_security_group_id'), '?')}"
        )
        lines.append(
            f"{item['type'].split('_')[-2]} {names.get(after['security_group_id'], '?')}: "
            f"{after['ip_protocol']} {after.get('from_port')}-{after.get('to_port')} {peer}"
        )
    return sorted(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("plans", type=Path)
    parser.add_argument("--infra", type=Path, default=ROOT / "infra")
    parser.add_argument("--environment", action="append", choices=ENVIRONMENTS)
    args = parser.parse_args()
    args.plans.mkdir(parents=True, exist_ok=True)
    failed = False
    for environment in args.environment or ENVIRONMENTS:
        inventory = Inventory(environment)
        counts = Counter()
        try:
            document = simulate(args.infra.resolve(), environment)
        except PlanError as error:
            problems = error.args[0]
        else:
            (args.plans / f"{environment}.json").write_text(json.dumps(document))
            for line in summarize(document["plan"], inventory):
                print(f"{environment} | {line}")
            problems = check(document["plan"], inventory, counts)
        for code, detail in problems:
            print(f"{code}: {environment}: {detail}")
        failed = failed or bool(problems)
        print(
            f"{environment}: {counts['resources']} of {len(inventory.resources)} "
            f"approved resources examined, {counts['compared']} attributes compared, "
            f"{counts['delegated']} delegated, {len(problems)} problems"
        )
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
