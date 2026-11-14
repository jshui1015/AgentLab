"""Conservative review gate for routine Python inside the Docker snapshot."""
import ast
from pathlib import PurePosixPath
from string import Formatter


_MODULES = {
    "collections", "functools", "heapq", "itertools", "math", "operator",
    "random", "typing", "unittest", "bisect", "__future__",
}
_NAMES = {
    "breakpoint", "compile", "delattr", "eval", "exec", "getattr", "globals",
    "help", "input", "locals", "open", "setattr", "vars",
}
_ATTRIBUTES = {
    "attrgetter", "format", "format_map", "loadTestsFromName",
    "loadTestsFromNames", "methodcaller", "mock", "patch", "sys",
}
_RESTRICTED_MEMBERS = {
    "inspect": {"signature"},
    "time": {"monotonic", "perf_counter", "process_time", "time"},
    "typing": {"Any", "Callable", "Dict", "Iterable", "Iterator", "List", "Literal",
               "Optional", "Sequence", "Set", "Tuple", "TypeAlias", "TypeVar", "Union"},
    "unittest": {"TestCase", "TestLoader", "TestResult", "TestSuite", "TextTestRunner", "main", "skip", "skipIf", "skipUnless"},
}


def _plain_literal_format(node):
    if node.attr != "format" or not isinstance(node.value, ast.Constant):
        return False
    if not isinstance(node.value.value, str):
        return False
    try:
        return all(field is None or (
            (not field or field.isdecimal() or field.isidentifier())
            and "{" not in spec and "}" not in spec
        ) for _, field, spec, _ in Formatter().parse(node.value.value))
    except ValueError:
        return False


def _literal_name_declarations(tree, name):
    return {
        statement.targets[0]
        for statement in tree.body
        if isinstance(statement, ast.Assign)
        and len(statement.targets) == 1
        and isinstance(statement.targets[0], ast.Name)
        and statement.targets[0].id == name
        and isinstance(statement.value, (ast.List, ast.Tuple))
        and all(isinstance(item, ast.Constant) and isinstance(item.value, str)
                for item in statement.value.elts)
    }


def _local_private_member(node, parents):
    if node.attr.startswith("__") or not isinstance(node.value, ast.Name):
        return False
    scope = parents.get(node)
    while scope is not None and not isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        scope = parents.get(scope)
    owner = parents.get(scope)
    if not isinstance(owner, ast.ClassDef) or isinstance(scope, ast.Lambda):
        return False
    positional = scope.args.posonlyargs + scope.args.args
    if not positional or positional[0].arg != node.value.id or node.value.id != "self":
        return False
    for statement in owner.body:
        if not isinstance(statement, ast.FunctionDef) or statement.name != "__init__":
            continue
        parameters = statement.args.posonlyargs + statement.args.args
        if not parameters or parameters[0].arg != "self":
            continue
        for assignment in statement.body:
            if isinstance(assignment, (ast.Assign, ast.AnnAssign)):
                targets = assignment.targets if isinstance(assignment, ast.Assign) else [assignment.target]
                if any(isinstance(target, ast.Attribute) and target.attr == node.attr
                       and isinstance(target.value, ast.Name) and target.value.id == "self"
                       for target in targets):
                    return True
    return any(
        isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef)) and statement.name == node.attr
        for statement in owner.body
    ) or node.attr in {
        item.value for target in _literal_name_declarations(owner, "__slots__")
        for item in parents[target].value.elts
    }


def _parent_init_call(node, parents):
    if node.attr != "__init__" or not isinstance(node.value, ast.Call):
        return False
    receiver = node.value
    call = parents.get(node)
    if (not isinstance(receiver.func, ast.Name) or receiver.func.id != "super"
            or receiver.args or receiver.keywords
            or not isinstance(call, ast.Call) or call.func is not node):
        return False
    scope = parents.get(call)
    while scope is not None and not isinstance(
        scope, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef,
                ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
    ):
        scope = parents.get(scope)
    return (isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef))
            and scope.name == "__init__" and isinstance(parents.get(scope), ast.ClassDef))


def review_reasons(snapshot, *, proposed_source=None):
    """Inspect all complete sources in the actual mounted copy."""
    local_test_modules = {
        path.stem for item in snapshot.manifest
        if (path := PurePosixPath(item["path"])).parent == PurePosixPath(".")
        and path.suffix == ".py" and path.stem.startswith("test_") and path.stem.isidentifier()
    }
    modules = _MODULES | _RESTRICTED_MEMBERS.keys() | {
        PurePosixPath(item["path"]).parts[0].removesuffix(".py")
        for item in snapshot.manifest if item["path"].endswith(".py")
    }
    reasons = []
    for item in snapshot.manifest:
        path = item["path"]
        if not path.lower().endswith(".py"):
            continue
        if proposed_source is not None and path != proposed_source[0]:
            continue
        try:
            source = (snapshot.root / path).read_bytes() if proposed_source is None else proposed_source[1]
            tree = ast.parse(source)
        except (SyntaxError, UnicodeError, RecursionError):
            reasons.append(f"{path}：无法解析 Python 源码")
            continue
        restricted = {
            alias.asname or alias.name: _RESTRICTED_MEMBERS[alias.name]
            for node in ast.walk(tree) if isinstance(node, ast.Import)
            for alias in node.names if alias.name in _RESTRICTED_MEMBERS
        }
        parents = {child: parent for parent in ast.walk(tree)
                   for child in ast.iter_child_nodes(parent)}
        declarations = _literal_name_declarations(tree, "__all__")
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                declarations.update(_literal_name_declarations(node, "__slots__"))
        for node in ast.walk(tree):
            if node in declarations:
                continue
            reason = None
            if isinstance(node, ast.Import):
                if any(alias.name not in modules for alias in node.names):
                    reason = "导入了常规算法和测试清单之外的模块"
            elif isinstance(node, ast.ImportFrom):
                if node.level or node.module not in modules or any(
                    alias.name == "*" or alias.name.startswith("_") or alias.name in _ATTRIBUTES
                    or (node.module in _RESTRICTED_MEMBERS
                        and alias.name not in _RESTRICTED_MEMBERS[node.module])
                    for alias in node.names
                ):
                    reason = "导入了需要人工检查的模块或成员"
            elif isinstance(node, ast.Name) and (
                node.id in _NAMES or (node.id.startswith("__") and node.id != "__name__")
            ) and not _reads_exports(node, parents.get(node)):
                reason = f"使用了需要审查的名称 {node.id}"
            elif isinstance(node, ast.Name) and node.id in restricted and not (
                isinstance(parents.get(node), ast.Attribute) and parents[node].value is node
            ):
                reason = "传递了需要人工检查的模块对象"
            elif isinstance(node, ast.Attribute) and (
                (node.attr.startswith("_") and node.attr != "__name__"
                    and not (node.attr == "__doc__" and isinstance(node.ctx, ast.Load))
                    and not _local_private_member(node, parents)
                    and not _parent_init_call(node, parents))
                or (node.attr in _ATTRIBUTES and not _plain_literal_format(node)
                    and not _loads_local_test(node, parents.get(node), local_test_modules))
                or (isinstance(node.value, ast.Name) and node.value.id in restricted
                    and node.attr not in restricted[node.value.id])
            ):
                reason = f"访问了需要审查的成员 {node.attr}"
            if reason:
                reasons.append(f"{path}：{reason}")
                break
    return reasons


def _loads_local_test(member, call, local_test_modules):
    return (
        member.attr == "loadTestsFromName"
        and isinstance(call, ast.Call) and call.func is member
        and len(call.args) == 1 and not call.keywords
        and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str)
        and call.args[0].value in local_test_modules
    )


def _reads_exports(name, call):
    return (
        name.id == "getattr" and isinstance(call, ast.Call) and call.func is name
        and len(call.args) in (2, 3) and not call.keywords
        and isinstance(call.args[1], ast.Constant) and call.args[1].value == "__all__"
    )
