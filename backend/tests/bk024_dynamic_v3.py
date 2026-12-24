"""Supplement the frozen /2 analyzer with structural and local-namespace checks."""

import ast
import re

from . import bk024_dynamic_sources as v2
from .ef06_support import module_path

_MODULE_SETTINGS = {"SESSION_ENGINE"}
_OBJECT_SETTINGS = {
    "DATABASE_ROUTERS",
    "PASSWORD_HASHERS",
    "EMAIL_BACKEND",
    "DEFAULT_EXCEPTION_REPORTER_FILTER",
}
_HANDLERS = {"handler400", "handler403", "handler404", "handler500"}
_LOCAL_PATH = re.compile(r"(?:apps|config)(?:[.:][A-Za-z_]\w*)+")
_INCLUDE_LOADERS = {
    "django.urls.include",
    "django.urls.conf.include",
    "django.conf.urls.include",
}
_LOADERS = {
    **dict.fromkeys(_INCLUDE_LOADERS, ("arg", "module")),
    "django.utils.module_loading.import_string": ("dotted_path", "object"),
    "importlib.import_module": ("name", "module"),
    "__import__": ("name", "module"),
}
# Comparisons verify the running settings identity of test/evaluation only.
_SETTINGS_COMPARISONS = {
    "backend/apps/documents/evaluation/corpus.py": "config.settings.evaluation",
    "backend/apps/institutions/cohort_reporting.py": "config.settings.test",
    "backend/apps/institutions/disclosure.py": "config.settings.test",
}


def _qualified(node, aliases):
    if isinstance(node, ast.Call) and v2._dotted(node.func) == "getattr":
        base = v2._argument(node, "object")
        attribute = v2._literal(v2._argument(node, "name", 1))
        if isinstance(attribute, str):
            return f"{v2._qualified(base, aliases)}.{attribute}"
    return v2._qualified(node, aliases)


def _aliases(tree):
    aliases = v2._imports(tree)
    assignments = [
        (target.id, value)
        for target, value in v2._assignments(ast.walk(tree))
        if isinstance(target, ast.Name)
    ]
    loaders = {*_LOADERS, "django.utils.module_loading.autodiscover_modules"}
    for _ in assignments:
        additions = {
            name: qualified
            for name, node in assignments
            if (qualified := _qualified(node, aliases)) in loaders
            and aliases.get(name) != qualified
        }
        if not additions:
            break
        aliases.update(additions)
    return aliases


def _settings(path, tree):
    for target, value in v2._assignments(ast.walk(tree)):
        name = v2._dotted(target)
        if path.startswith("backend/config/settings/"):
            if name in _MODULE_SETTINGS | _OBJECT_SETTINGS:
                kind = "module" if name in _MODULE_SETTINGS else "object"
                for entry in v2._targets(value, name):
                    yield v2.Reference(name, entry, kind)
        if name.rpartition(".")[2] in _HANDLERS:
            if isinstance(value, (ast.Name, ast.Attribute)):
                continue  # Python callable bound by static imports or definitions.
            for entry in v2._targets(value, name):
                yield v2.Reference(name, entry, "object")


def _drf_update(call):
    for mapping in call.args:
        assert isinstance(mapping, ast.Dict), "review computed REST_FRAMEWORK.update"
        yield from v2._fields(mapping, v2._DRF_IMPORTS)
    for entry in call.keywords:
        if entry.arg is None:
            assert isinstance(entry.value, ast.Dict), (
                "review expanded REST_FRAMEWORK.update"
            )
            yield from v2._fields(entry.value, v2._DRF_IMPORTS)
        elif entry.arg in v2._DRF_IMPORTS:
            yield entry.arg, entry.value


def _calls(tree):
    original = v2._imports(tree)
    aliases = _aliases(tree)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        qualified = _qualified(node.func, aliases)
        if qualified in _LOADERS and (
            qualified != v2._qualified(node.func, original)
            or qualified in _INCLUDE_LOADERS - {"django.urls.include"}
        ):
            keyword, kind = _LOADERS[qualified]
            value = v2._argument(node, keyword)
            if qualified in _INCLUDE_LOADERS and isinstance(
                value, (ast.Tuple, ast.List)
            ):
                assert value.elts, "empty django.urls.include target"
                value = value.elts[0]
            for entry in v2._targets(value, qualified):
                if qualified == "importlib.import_module" and entry.startswith("."):
                    package = v2._literal(v2._argument(node, "package", 1))
                    assert isinstance(package, str), "review relative dynamic import"
                    entry = v2.resolve_name(entry, package)
                yield v2.Reference(qualified, entry, kind)
        elif qualified == "REST_FRAMEWORK.update":
            for key, value in _drf_update(node):
                site = f"REST_FRAMEWORK.update.{key}"
                for entry in v2._targets(value, site):
                    yield v2.Reference(site, entry, "object")
        elif qualified == "django.utils.module_loading.autodiscover_modules":
            for argument in node.args:
                assert isinstance(v2._literal(argument), str), (
                    "review computed autodiscovery"
                )
                yield v2.Reference(qualified, argument.value, "discovery")


def inventory(sources, paths):
    captured = {tuple(entry) for entry in v2.inventory(sources, paths)}
    covered = {(path, target) for path, _, target, _ in captured}
    app_names = {target for _, site, target, _ in captured if site == "AppConfig.name"}
    trees = {path: ast.parse(sources[path], filename=path) for path in sorted(paths)}

    def capture(source, ref):
        target, _ = v2._local_target(ref, sources, trees)
        if target is not None:
            assert target in paths, (
                f"unprotected dynamic dependency: {source}: {ref.site} -> {target}"
            )
            captured.add((source, ref.site, ref.target, target))

    for source, tree in trees.items():
        for ref in (*_settings(source, tree), *_calls(tree)):
            if ref.kind == "discovery":
                captured.add((source, ref.site, ref.target, source))
                for app in app_names:
                    target = f"{app}.{ref.target}"
                    if module_path(target, sources):
                        capture(source, v2.Reference(ref.site, target, "module"))
            else:
                capture(source, ref)
            covered.add((source, ref.target))

        ignored = {
            operand
            for node in ast.walk(tree)
            if isinstance(node, ast.Compare)
            for operand in node.comparators
            if isinstance(operand, ast.Constant)
            and operand.value == _SETTINGS_COMPARISONS.get(source)
        }
        for node in ast.walk(tree):
            target = v2._literal(node)
            if (
                isinstance(target, str)
                and _LOCAL_PATH.fullmatch(target)
                and (source, target) not in covered
                and node not in ignored
            ):
                kind = "module" if module_path(target, sources) else "object"
                capture(source, v2.Reference("local import-like string", target, kind))
    return [list(entry) for entry in sorted(captured)]
