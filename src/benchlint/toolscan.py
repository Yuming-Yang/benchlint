"""Infer whether a tool can write to the environment, from its source alone.

tau-bench v1 tools are classes with a static ``invoke(data, ...)`` method that
reads and mutates the ``data`` dict in place. tau2 tools declare their kind
with ``@is_tool(ToolType.READ | WRITE | GENERIC)``. Both are read with ``ast``;
no tool code is imported or run.

The v1 analysis is a small taint pass: names bound from ``data`` (through
subscripts, attribute access, method calls such as ``.values()``, loops and
comprehensions) are tainted, and any assignment into, deletion from, or
mutating method call on a tainted value marks the tool as a writer. It is
conservative in one direction only: a copy of tainted data (``x = data[k].copy()``)
stays tainted, so mutating the copy is reported as a write. Classifying a reader
as a writer can only lower benchlint's degenerate-agent pass counts, never
raise them.
"""

from __future__ import annotations

import ast
from pathlib import Path

from benchlint.model import ToolKind

MUTATING_METHODS = frozenset(
    {
        "append",
        "extend",
        "insert",
        "pop",
        "popitem",
        "remove",
        "clear",
        "update",
        "setdefault",
        "sort",
        "reverse",
        "add",
        "discard",
    }
)


def root_name(node: ast.AST) -> str | None:
    """The variable an expression ultimately reads from, if any."""
    while True:
        match node:
            case ast.Name(id=name):
                return name
            case ast.Subscript(
                value=ast.ListComp(generators=gens) | ast.GeneratorExp(generators=gens)
            ):
                # An element picked out of a comprehension aliases the iterated data.
                node = gens[0].iter
            case ast.Subscript(value=inner) | ast.Attribute(value=inner):
                node = inner
            case ast.Call(func=ast.Attribute(value=inner)):
                node = inner
            case _:
                # Literals and bare comprehensions build fresh containers.
                return None


def _target_names(target: ast.AST) -> list[str]:
    match target:
        case ast.Name(id=name):
            return [name]
        case ast.Tuple(elts=elts) | ast.List(elts=elts):
            return [n for e in elts for n in _target_names(e)]
        case ast.Starred(value=inner):
            return _target_names(inner)
        case _:
            return []


def _taint(func: ast.FunctionDef, param: str) -> set[str]:
    """Names that alias ``param`` or something reachable from it (fixpoint)."""
    tainted = {param}
    changed = True
    while changed:
        changed = False
        for node in ast.walk(func):
            new: list[str] = []
            match node:
                case ast.Assign(targets=targets, value=value):
                    if isinstance(value, ast.Tuple) and len(targets) == 1:
                        tgt = targets[0]
                        if isinstance(tgt, ast.Tuple) and len(tgt.elts) == len(value.elts):
                            for t, v in zip(tgt.elts, value.elts, strict=True):
                                if root_name(v) in tainted:
                                    new += _target_names(t)
                    elif root_name(value) in tainted:
                        for t in targets:
                            new += _target_names(t)
                case ast.For(target=target, iter=it) | ast.comprehension(target=target, iter=it):
                    if root_name(it) in tainted:
                        new += _target_names(target)
                case ast.NamedExpr(target=target, value=value):
                    if root_name(value) in tainted:
                        new += _target_names(target)
            for name in new:
                if name not in tainted:
                    tainted.add(name)
                    changed = True
    return tainted


def mutations(func: ast.FunctionDef, param: str = "data") -> list[int]:
    """Line numbers where ``func`` mutates something reachable from ``param``."""
    tainted = _taint(func, param)
    lines: list[int] = []
    for node in ast.walk(func):
        match node:
            case ast.Assign(targets=targets):
                for t in targets:
                    if isinstance(t, ast.Subscript | ast.Attribute) and root_name(t) in tainted:
                        lines.append(node.lineno)
            case ast.AugAssign(target=t) | ast.AnnAssign(target=t):
                if isinstance(t, ast.Subscript | ast.Attribute) and root_name(t) in tainted:
                    lines.append(node.lineno)
            case ast.Delete(targets=targets):
                if any(root_name(t) in tainted for t in targets):
                    lines.append(node.lineno)
            case ast.Call(func=ast.Attribute(value=recv, attr=attr)):
                if attr in MUTATING_METHODS and root_name(recv) in tainted:
                    lines.append(node.lineno)
    return sorted(set(lines))


def _tool_name_from_info(cls: ast.ClassDef) -> str | None:
    """Read ``get_info()["function"]["name"]`` from a literal return dict."""
    for node in ast.walk(cls):
        if isinstance(node, ast.FunctionDef) and node.name == "get_info":
            for ret in ast.walk(node):
                if isinstance(ret, ast.Return) and ret.value is not None:
                    try:
                        info = ast.literal_eval(ret.value)
                    except ValueError:
                        return None
                    return info.get("function", {}).get("name")
    return None


def classify_v1_tool_source(source: str) -> dict[str, ToolKind]:
    """Classify each tool class defined in one tau-bench v1 tool module."""
    out: dict[str, ToolKind] = {}
    for cls in ast.walk(ast.parse(source)):
        if not isinstance(cls, ast.ClassDef):
            continue
        name = _tool_name_from_info(cls)
        invoke = next(
            (n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "invoke"),
            None,
        )
        if name is None or invoke is None:
            continue
        params = [a.arg for a in invoke.args.args]
        uses_data = any(
            isinstance(n, ast.Name) and n.id == "data"
            for stmt in invoke.body
            for n in ast.walk(stmt)
        )
        if "data" not in params or not uses_data:
            out[name] = ToolKind.GENERIC
        elif mutations(invoke, "data"):
            out[name] = ToolKind.WRITE
        else:
            out[name] = ToolKind.READ
    return out


def classify_v1_tools(tools_dir: Path) -> dict[str, ToolKind]:
    out: dict[str, ToolKind] = {}
    for path in sorted(tools_dir.glob("*.py")):
        out.update(classify_v1_tool_source(path.read_text()))
    return out


_TAU2_KINDS = {
    "READ": ToolKind.READ,
    "WRITE": ToolKind.WRITE,
    "GENERIC": ToolKind.GENERIC,
    "THINK": ToolKind.GENERIC,
}


def classify_tau2_tool_source(source: str) -> dict[str, ToolKind]:
    """Read ``@is_tool(ToolType.X)`` decorators from a tau2 ``tools.py``."""
    out: dict[str, ToolKind] = {}
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.FunctionDef):
            continue
        for dec in node.decorator_list:
            if (
                isinstance(dec, ast.Call)
                and isinstance(dec.func, ast.Name)
                and dec.func.id == "is_tool"
                and dec.args
            ):
                kind = ast.unparse(dec.args[0]).rsplit(".", 1)[-1]
                out[node.name] = _TAU2_KINDS.get(kind, ToolKind.UNKNOWN)
    return out
