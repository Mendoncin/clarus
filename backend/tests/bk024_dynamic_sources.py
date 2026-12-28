"""Read known Django, DRF and Celery import sites without starting the application."""

import ast
from importlib.util import resolve_name
from typing import NamedTuple

from .ef06_support import module_path, sha

_DJANGO_IMPORTS = {
    "ROOT_URLCONF": "module",
    "WSGI_APPLICATION": "object",
    "ASGI_APPLICATION": "object",
    "INSTALLED_APPS": "app",
    "MIDDLEWARE": "object",
    "AUTHENTICATION_BACKENDS": "object",
    "CSRF_FAILURE_VIEW": "object",
    "LOGGING_CONFIG": "object",
    "CELERY_IMPORTS": "module",
    "CELERY_INCLUDE": "module",
}
# Only fields that the frameworks interpret as import strings.
_DRF_IMPORTS = {
    "DEFAULT_RENDERER_CLASSES",
    "DEFAULT_PARSER_CLASSES",
    "DEFAULT_AUTHENTICATION_CLASSES",
    "DEFAULT_PERMISSION_CLASSES",
    "DEFAULT_THROTTLE_CLASSES",
    "DEFAULT_CONTENT_NEGOTIATION_CLASS",
    "DEFAULT_METADATA_CLASS",
    "DEFAULT_VERSIONING_CLASS",
    "DEFAULT_PAGINATION_CLASS",
    "DEFAULT_FILTER_BACKENDS",
    "DEFAULT_SCHEMA_CLASS",
    "EXCEPTION_HANDLER",
    "TEST_REQUEST_RENDERER_CLASSES",
    "UNAUTHENTICATED_USER",
    "UNAUTHENTICATED_TOKEN",
    "VIEW_NAME_FUNCTION",
    "VIEW_DESCRIPTION_FUNCTION",
}
_SPECTACULAR_IMPORTS = {
    "DEFAULT_GENERATOR_CLASS",
    "SERVE_AUTHENTICATION",
    "SERVE_PERMISSIONS",
    "POSTPROCESSING_HOOKS",
    "PREPROCESSING_HOOKS",
    "GET_LIB_DOC_EXCLUDES",
    "GET_MOCK_REQUEST",
    "SORT_OPERATIONS",
    "SORT_OPERATION_PARAMETERS",
    "AUTHENTICATION_WHITELIST",
    "RENDERER_WHITELIST",
    "PARSER_WHITELIST",
    "WEBHOOKS",
}
_BACKEND_FIELDS = {
    "CACHES": {"BACKEND"},
    "MAILERS": {"BACKEND"},
    "STORAGES": {"BACKEND"},
    "TEMPLATES": {"BACKEND", "context_processors"},
    "AUTH_PASSWORD_VALIDATORS": {"NAME"},
    "LOGGING": {"()", "class"},
    "OBSERVABILITY_LOGGING": {"()", "class"},
}


class Reference(NamedTuple):
    site: str
    target: str
    kind: str


def _assignments(nodes):
    for node in nodes:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                yield target, node.value
        elif (
            isinstance(node, (ast.AnnAssign, ast.AugAssign)) and node.value is not None
        ):
            yield node.target, node.value


def _literal(node):
    return node.value if isinstance(node, ast.Constant) else None


def _targets(node, site):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value
    elif isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        for entry in node.elts:
            yield from _targets(entry, site)
    elif isinstance(node, ast.IfExp):
        yield from _targets(node.body, site)
        yield from _targets(node.orelse, site)
    else:
        assert isinstance(node, ast.Constant) and (
            node.value is None or node.value is False
        ), f"unsupported dynamic value at {site}"


def _fields(node, keys):
    for item in ast.walk(node):
        if isinstance(item, ast.Dict):
            for key, value in zip(item.keys, item.values, strict=True):
                if isinstance(_literal(key), str) and _literal(key) in keys:
                    yield _literal(key), value


def _settings(tree):
    for target, value in _assignments(ast.walk(tree)):
        if isinstance(target, ast.Name):
            name = target.id
            if name in _DJANGO_IMPORTS:
                for setting in _targets(value, name):
                    yield Reference(name, setting, _DJANGO_IMPORTS[name])
            elif name in _BACKEND_FIELDS:
                # The LOGGING alias is a static import of the inspected mapping.
                if isinstance(value, ast.Name):
                    assert name == "LOGGING" and value.id == "OBSERVABILITY_LOGGING"
                    continue
                for key, entry in _fields(value, _BACKEND_FIELDS[name]):
                    for setting in _targets(entry, name):
                        yield Reference(f"{name}.{key}", setting, "object")
            elif name in {"REST_FRAMEWORK", "SPECTACULAR_SETTINGS"}:
                keys = (
                    _DRF_IMPORTS if name == "REST_FRAMEWORK" else _SPECTACULAR_IMPORTS
                )
                for key, entry in _fields(value, keys):
                    for setting in _targets(entry, f"{name}.{key}"):
                        yield Reference(f"{name}.{key}", setting, "object")
                if name == "SPECTACULAR_SETTINGS":
                    # Inline lists define choices. String values are imported.
                    for _, overrides in _fields(value, {"ENUM_NAME_OVERRIDES"}):
                        assert isinstance(overrides, ast.Dict)
                        for entry in overrides.values:
                            if isinstance(_literal(entry), str):
                                yield Reference(
                                    "ENUM_NAME_OVERRIDES", entry.value, "object"
                                )
        elif isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name):
            name, key = target.value.id, _literal(target.slice)
            if (
                name == "REST_FRAMEWORK"
                and isinstance(key, str)
                and key in _DRF_IMPORTS
            ):
                for setting in _targets(value, f"{name}.{key}"):
                    yield Reference(f"{name}.{key}", setting, "object")


def _dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _dotted(node.value)
        if prefix:
            return f"{prefix}.{node.attr}"
    return ""


def _imports(tree):
    names = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(
                (
                    item.asname or item.name.split(".")[0],
                    item.name if item.asname else item.name.split(".")[0],
                )
                for item in node.names
            )
        elif isinstance(node, ast.ImportFrom) and not node.level:
            names.update(
                (item.asname or item.name, f"{node.module}.{item.name}")
                for item in node.names
            )
    return names


def _qualified(node, imports):
    name, _, suffix = _dotted(node).partition(".")
    return ".".join(filter(None, (imports.get(name, name), suffix)))


def _argument(call, keyword, index=0):
    if len(call.args) > index:
        return call.args[index]
    return next((entry.value for entry in call.keywords if entry.arg == keyword), None)


def _calls(path, tree):
    imports = _imports(tree)
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call):
            continue
        name, _, suffix = _dotted(call.func).partition(".")
        qualified = _qualified(call.func, imports)
        if qualified == "django.urls.include":
            value = _argument(call, "arg")
            # The DRF router supplies URL objects, not an import string.
            if (
                path == "backend/apps/accounts/urls.py"
                and _dotted(value) == "router.urls"
            ):
                assignments = [
                    (target, assigned)
                    for target, assigned in _assignments(ast.walk(tree))
                    if _dotted(target) in {"router", "router.urls"}
                ]
                assert len(assignments) == 1, "expected one DRF router declaration"
                target, assigned = assignments[0]
                assert (
                    _dotted(target) == "router"
                    and isinstance(assigned, ast.Call)
                    and _qualified(assigned.func, imports)
                    == "rest_framework.routers.SimpleRouter"
                ), "expected SimpleRouter URL objects"
                continue
            if isinstance(value, (ast.Tuple, ast.List)):
                assert value.elts, "empty django.urls.include target"
                value = value.elts[0]
            for target in _targets(value, "django.urls.include"):
                yield Reference("include()", target, "module")
        elif qualified in {
            "importlib.import_module",
            "__import__",
            "django.utils.module_loading.import_string",
        }:
            value = _argument(
                call, "dotted_path" if qualified.endswith("import_string") else "name"
            )
            kind = "object" if qualified.endswith("import_string") else "module"
            for target in _targets(value, qualified):
                if target.startswith("."):
                    package = _literal(_argument(call, "package", 1))
                    assert qualified == "importlib.import_module" and isinstance(
                        package, str
                    ), f"unsupported relative dynamic import at {path}"
                    target = resolve_name(target, package)
                yield Reference(qualified, target, kind)
        elif qualified in {"os.environ.setdefault", "os.environ.__setitem__"} and (
            _literal(_argument(call, "key")) == "DJANGO_SETTINGS_MODULE"
        ):
            for target in _targets(
                _argument(call, "default", 1), "DJANGO_SETTINGS_MODULE"
            ):
                yield Reference("DJANGO_SETTINGS_MODULE", target, "module")
        elif name in _DJANGO_IMPORTS and suffix in {"append", "extend", "insert"}:
            for target in _targets(
                _argument(call, "value", int(suffix == "insert")), name
            ):
                yield Reference(name, target, _DJANGO_IMPORTS[name])
        elif (
            path == "backend/config/celery.py" and qualified == "app.config_from_object"
        ):
            for target in _targets(_argument(call, "obj"), qualified):
                yield Reference(
                    "Celery.config_from_object",
                    target,
                    "module" if ":" not in target else "object",
                )
        elif (
            path == "backend/config/celery.py" and qualified == "app.autodiscover_tasks"
        ):
            assert not call.args and not call.keywords, (
                "review new Celery autodiscovery configuration"
            )
            yield Reference("Celery.autodiscover_tasks", "config.celery.app", "object")
        elif qualified == "subprocess.run" and isinstance(
            _argument(call, "args"), (ast.List, ast.Tuple)
        ):
            args = _argument(call, "args").elts
            for flag, value in zip(args, args[1:]):
                if _literal(flag) == "-m":
                    for target in _targets(value, "subprocess -m"):
                        yield Reference("subprocess -m", target, "module")


def _definitions(nodes):
    values = {
        target.id: value
        for target, value in _assignments(nodes)
        if isinstance(target, ast.Name)
    }
    values.update(
        (node.name, node)
        for node in nodes
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
    )
    return values


def _local_target(ref, sources, trees):
    name = ref.target.replace(":", ".", 1)
    namespace = name.split(".")[0]
    if namespace not in {"apps", "config"} and module_path(namespace, sources) is None:
        return None, None
    module, _, symbol = name.rpartition(".") if ref.kind != "module" else (name, "", "")
    path = module_path(module, sources)
    assert path is not None, f"unresolved dynamic module: {ref.site} -> {ref.target}"
    if not symbol:
        return path, None
    tree = trees.get(path) or ast.parse(sources[path], filename=path)
    definitions = _definitions(tree.body)
    assert symbol in definitions, (
        f"unresolved dynamic object: {ref.site} -> {ref.target}"
    )
    return path, definitions[symbol]


def inventory(sources, paths):
    trees = {path: ast.parse(sources[path], filename=path) for path in sorted(paths)}
    references = [
        (path, ref)
        for path, tree in trees.items()
        for ref in (
            *_calls(path, tree),
            *(_settings(tree) if path.startswith("backend/config/settings/") else ()),
        )
    ]
    autodiscovery = any(
        ref.site == "Celery.autodiscover_tasks" for _, ref in references
    )
    captured = set()
    for source, ref in references:
        path, definition = _local_target(ref, sources, trees)
        if path is None:
            continue
        assert path in paths, (
            f"unprotected dynamic dependency: {source}: {ref.site} -> {path}"
        )
        captured.add((source, ref.site, ref.target, path))
        if ref.kind != "app":
            continue
        assert isinstance(definition, ast.ClassDef), (
            f"expected explicit AppConfig: {ref.target}"
        )
        members = _definitions(definition.body)
        if "default_site" in members:
            imports = _imports(trees[path])
            assert any(
                _qualified(base, imports) == "django.contrib.admin.apps.AdminConfig"
                for base in definition.bases
            ), f"expected Django Admin autodiscovery: {ref.target}"
            for site in _targets(members["default_site"], "AppConfig.default_site"):
                references.append(
                    (path, Reference("AppConfig.default_site", site, "object"))
                )
        if "ready" in members:
            ready = members["ready"]
            first = min(
                [
                    ready.lineno,
                    *(node.lineno for node in getattr(ready, "decorator_list", ())),
                ]
            )
            lines = sources[path].splitlines(keepends=True)
            fingerprint = sha(b"".join(lines[first - 1 : ready.end_lineno]))
            captured.add(
                (path, "AppConfig.ready", f"{ref.target}.ready@{fingerprint}", path)
            )
        if "name" in members:
            for name in _targets(members["name"], "AppConfig.name"):
                references.append((path, Reference("AppConfig.name", name, "module")))
                for suffix in (
                    ("models", "admin", "tasks")
                    if autodiscovery
                    else ("models", "admin")
                ):
                    target = f"{name}.{suffix}"
                    if module_path(target, sources):
                        references.append(
                            (path, Reference(f"discovery.{suffix}", target, "module"))
                        )
    return [list(entry) for entry in sorted(captured)]
