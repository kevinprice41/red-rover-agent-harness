"""Check and execute Python scripts against pinned application libraries."""

from __future__ import annotations

import ast
import hashlib
from types import ModuleType, SimpleNamespace
from typing import Any

ALLOWED_STDLIB = {"json", "math", "datetime", "collections", "itertools", "functools", "typing"}
ALLOWED_RUNTIME = {"redrover.script"}
FORBIDDEN_NAMES = {"eval", "exec", "open", "compile", "__import__", "getattr", "os", "sys", "socket", "subprocess"}


class ScriptError(RuntimeError):
    pass


class ScriptInput(SimpleNamespace):
    def get(self, key: str, default: Any = None) -> Any:
        return getattr(self, key, default)


def source_digest(source: str) -> str:
    return "sha256:" + hashlib.sha256(source.encode("utf-8")).hexdigest()


def check_script(source: str, allowed_imports: set[str]) -> None:
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise ScriptError(f"script is not valid Python: {exc}") from exc
    allowed_roots = {name.split(".", 1)[0] for name in allowed_imports} | ALLOWED_STDLIB | {"redrover"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                _allow_import(alias.name, allowed_imports)
        elif isinstance(node, ast.ImportFrom):
            _allow_import(node.module or "", allowed_imports)
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            raise ScriptError(f"script uses forbidden name {node.id}")
        elif isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_NAMES:
            raise ScriptError(f"script uses forbidden name {node.attr}")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_NAMES:
            raise ScriptError(f"script calls forbidden name {node.func.id}")
        elif isinstance(node, ast.Attribute):
            root = _attribute_root(node)
            if root in {"domain", "bff", "knowledge", "documents", "web"} and root not in allowed_roots:
                raise ScriptError(f"script imports library {root} that the run did not pin")
    if "def run(" not in source:
        raise ScriptError("script must define run(input)")


def execute_script(source: str, libraries: dict[str, Any], payload: dict[str, Any], allowed_imports: set[str]) -> Any:
    check_script(source, allowed_imports)
    runtime = ModuleType("redrover.script")
    runtime.ScriptInput = ScriptInput
    redrover = ModuleType("redrover")
    redrover.script = runtime
    globs: dict[str, Any] = {
        "__builtins__": _safe_builtins(allowed_imports),
        "redrover": redrover,
        **libraries,
    }
    locs: dict[str, Any] = {}
    try:
        exec(compile(source, "<script>", "exec"), globs, locs)  # noqa: S102
    except ScriptError:
        raise
    except Exception as exc:
        raise ScriptError(str(exc)) from exc
    runner = locs.get("run") or globs.get("run")
    if callable(runner):
        try:
            return runner(ScriptInput(**payload))
        except Exception as exc:
            raise ScriptError(str(exc)) from exc
    if "result" in locs:
        return locs["result"]
    raise ScriptError("script did not return a value")


def _allow_import(name: str, allowed_imports: set[str]) -> None:
    if name in ALLOWED_STDLIB or name in ALLOWED_RUNTIME or name == "redrover":
        return
    if name in allowed_imports or any(item == name or item.startswith(name + ".") for item in allowed_imports):
        return
    raise ScriptError(f"script imports {name} which is not on the allow-list")


def _attribute_root(node: ast.Attribute) -> str | None:
    current: ast.AST = node
    while isinstance(current, ast.Attribute):
        current = current.value
    if isinstance(current, ast.Name):
        return current.id
    return None


def _safe_builtins(allowed_imports: set[str]) -> dict[str, Any]:
    allowed = {
        "abs": abs,
        "all": all,
        "any": any,
        "bool": bool,
        "dict": dict,
        "enumerate": enumerate,
        "filter": filter,
        "float": float,
        "int": int,
        "isinstance": isinstance,
        "len": len,
        "list": list,
        "map": map,
        "max": max,
        "min": min,
        "range": range,
        "reversed": reversed,
        "set": set,
        "sorted": sorted,
        "str": str,
        "sum": sum,
        "tuple": tuple,
        "zip": zip,
        "True": True,
        "False": False,
        "None": None,
        "Exception": Exception,
        "ValueError": ValueError,
        "KeyError": KeyError,
        "TypeError": TypeError,
    }

    def _import(name: str, globals=None, locals=None, fromlist=(), level=0):  # noqa: A002
        _allow_import(name, allowed_imports)
        if name == "redrover.script" or name == "redrover":
            runtime = ModuleType("redrover.script")
            runtime.ScriptInput = ScriptInput
            module = ModuleType("redrover")
            module.script = runtime
            return runtime if name == "redrover.script" else module
        return __import__(name, globals, locals, fromlist, level)

    allowed["__import__"] = _import
    return allowed
