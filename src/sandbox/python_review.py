"""Conservative review gate for routine Python inside the Docker snapshot."""
import ast
import re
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
    "decimal": {"Decimal", "InvalidOperation", "ROUND_CEILING", "ROUND_DOWN", "ROUND_FLOOR",
                "ROUND_HALF_DOWN", "ROUND_HALF_EVEN", "ROUND_HALF_UP", "ROUND_UP", "ROUND_05UP"},
    "html": {"escape", "unescape"},
    "re": {"compile", "escape", "findall", "finditer", "fullmatch", "match", "search", "split", "sub", "subn",
           "ASCII", "DOTALL", "IGNORECASE", "MULTILINE", "VERBOSE", "I", "M", "S", "X", "error"},
    "argparse": {"ArgumentParser", "ArgumentTypeError", "Namespace"},
    "datetime": {"date", "datetime", "time", "timedelta", "timezone"},
    "json": {"dump", "dumps", "load", "loads", "JSONDecodeError"},
    "csv": {"reader", "writer", "DictReader", "DictWriter", "Error"},
    "inspect": {"signature"},
    "io": {"StringIO", "BytesIO"},
    "contextlib": {"redirect_stdout", "redirect_stderr"},
    "time": {"monotonic", "perf_counter", "process_time", "time"},
    "typing": {"Any", "Callable", "Dict", "Iterable", "Iterator", "List", "Literal",
               "Optional", "Sequence", "Set", "Tuple", "TypeAlias", "TypeVar", "Union"},
    "unittest": {"TestCase", "defaultTestLoader", "TestLoader", "TestResult", "TestSuite", "TextTestRunner", "main", "skip", "skipIf", "skipUnless"},
}


def application_env_key(key):
    return key in {"DATABASE", "DATABASE_PATH", "TESTING"} or bool(re.fullmatch(r"[A-Z][A-Z0-9_]*_(?:DB|DB_PATH|DATABASE|DATABASE_PATH|DATA_DIR|DATA_PATH)", key))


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


def _scoped_cli_uses(tree, parents, scripts):
    """Recognize literal Python argv and files owned by a scoped temp directory."""
    uses = set()
    nodes = list(ast.walk(tree))
    special = {"sys", "os", "tempfile", "subprocess"}

    def module_member(node, module, name):
        return (isinstance(node, ast.Attribute) and node.attr == name
                and isinstance(node.value, ast.Name) and node.value.id == module)

    def literal(node, types):
        return isinstance(node, ast.Constant) and type(node.value) in types

    def no_rebinding(name, binding):
        return all(
            node is binding or not (
                isinstance(node, ast.Name) and node.id == name and not isinstance(node.ctx, ast.Load)
                or isinstance(node, ast.arg) and node.arg == name
                or isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.ExceptHandler))
                and node.name == name
                or isinstance(node, (ast.MatchAs, ast.MatchStar)) and node.name == name
                or isinstance(node, ast.MatchMapping) and node.rest == name
                or isinstance(node, ast.alias) and (node.asname or node.name.split(".")[0]) == name
                and not (name in special and node.name == name and node.asname is None
                         and isinstance(parents[node], ast.Import))
            ) for node in nodes
        )

    def mark(member):
        uses.add(member)
        uses.add(member.value)

    if no_rebinding("sys", None):
        for statement in tree.body:
            if not isinstance(statement, ast.If):
                continue
            guard = statement.test
            if not (isinstance(guard, ast.Compare) and isinstance(guard.left, ast.Name)
                    and guard.left.id == "__name__" and len(guard.ops) == 1
                    and isinstance(guard.ops[0], ast.Eq) and literal(guard.comparators[0], {str})
                    and guard.comparators[0].value == "__main__"):
                continue
            for entry in statement.body:
                if not isinstance(entry, ast.Expr) or not isinstance(entry.value, ast.Call):
                    continue
                exit_call = entry.value
                if (not module_member(exit_call.func, "sys", "exit")
                        or len(exit_call.args) != 1 or exit_call.keywords):
                    continue
                main_call = exit_call.args[0]
                if (not isinstance(main_call, ast.Call) or not isinstance(main_call.func, ast.Name)
                        or main_call.func.id != "main" or len(main_call.args) != 1 or main_call.keywords):
                    continue
                argv = main_call.args[0]
                if (isinstance(argv, ast.Subscript) and module_member(argv.value, "sys", "argv")
                        and isinstance(argv.slice, ast.Slice) and literal(argv.slice.lower, {int})
                        and argv.slice.lower.value == 1 and argv.slice.upper is None and argv.slice.step is None):
                    mark(argv.value)
                    mark(exit_call.func)

    bindings = {}
    for scope in (node for node in nodes if isinstance(node, ast.With)):
        for item in scope.items:
            call, name = item.context_expr, item.optional_vars
            if (isinstance(call, ast.Call) and module_member(call.func, "tempfile", "TemporaryDirectory")
                    and no_rebinding("tempfile", None) and not call.args and not call.keywords
                    and isinstance(name, ast.Name) and no_rebinding(name.id, name)):
                bindings[name.id] = set().union(*(set(ast.walk(statement)) for statement in scope.body))
                mark(call.func)

    def temp_path(node, call):
        if not isinstance(node, ast.Call) or len(node.args) != 2 or node.keywords:
            return None
        join = node.func
        if (not isinstance(join, ast.Attribute) or join.attr != "join"
                or not module_member(join.value, "os", "path") or not no_rebinding("os", None)):
            return None
        directory, filename = node.args
        if (not isinstance(directory, ast.Name) or call not in bindings.get(directory.id, ())
                or not literal(filename, {str}) or filename.value in {"", ".", ".."}
                or any(char in filename.value for char in ("/", chr(92), ":", chr(0)))):
            return None
        return join

    for call in (node for node in nodes if isinstance(node, ast.Call)):
        if (isinstance(call.func, ast.Name) and call.func.id == "open"
                and no_rebinding("open", None) and 1 <= len(call.args) <= 2):
            path = temp_path(call.args[0], call)
            mode = call.args[1] if len(call.args) == 2 else ast.Constant("r")
            if (path is not None and literal(mode, {str}) and mode.value in {"r", "w", "a", "x", "rb", "wb"}
                    and all(arg.arg == "encoding" and literal(arg.value, {str}) and arg.value.value == "utf-8"
                            for arg in call.keywords)):
                uses.add(call.func)
                mark(path)
                mark(path.value)
        if (isinstance(call.func, ast.Attribute) and call.func.attr in {"exists", "isfile"}
                and module_member(call.func.value, "os", "path") and not call.keywords and len(call.args) == 1):
            path = temp_path(call.args[0], call)
            if path is not None:
                uses.add(call.func)
                mark(call.func.value)
                mark(path)
                mark(path.value)
        if (module_member(call.func, "os", "replace") and not call.keywords and len(call.args) == 2):
            source, target = (temp_path(arg, call) for arg in call.args)
            if (source is not None and target is not None
                    and call.args[0].args[0].id == call.args[1].args[0].id):
                mark(call.func)
                for path in (source, target):
                    mark(path)
                    mark(path.value)
        if (not module_member(call.func, "subprocess", "run")
                or not no_rebinding("subprocess", None) or not no_rebinding("sys", None)
                or len(call.args) != 1 or not isinstance(call.args[0], (ast.List, ast.Tuple))):
            continue
        argv = call.args[0].elts
        if (len(argv) < 2 or not module_member(argv[0], "sys", "executable")
                or not literal(argv[1], {str}) or argv[1].value not in scripts):
            continue
        allowed_flags = {"capture_output", "check", "text"}
        if not all((arg.arg in allowed_flags and literal(arg.value, {bool}))
                   or (arg.arg == "timeout" and literal(arg.value, {int}) and 0 < arg.value.value <= 30)
                   or (arg.arg == "encoding" and literal(arg.value, {str}) and arg.value.value == "utf-8")
                   for arg in call.keywords):
            continue
        paths = [temp_path(arg, call) for arg in argv[2:] if not literal(arg, {str})]
        if any(path is None for path in paths):
            continue
        mark(call.func)
        mark(argv[0])
        for path in paths:
            mark(path)
            mark(path.value)

    # Every use of these modules must be one of the recognized operations.
    # Bare or aliased imports and any additional attribute access remain reviewable.
    for name in special:
        names = [node for node in nodes if isinstance(node, ast.Name) and node.id == name]
        if names and all(node in uses for node in names):
            yield name, uses


_CLI_MEMBERS = {
    "contextlib": {"contextmanager", "redirect_stdout", "redirect_stderr"},
    "importlib": {"reload"},
    "pytest": {"fixture", "mark", "main", "raises", "approx"},
    "sqlite3": {"connect", "Row", "Error", "IntegrityError", "OperationalError", "DatabaseError"},
    "flask": {"Flask", "g", "request", "jsonify", "render_template", "render_template_string", "redirect", "url_for", "abort", "Response", "session"},
    "os": {"path", "environ", "getenv", "replace", "rename", "remove", "unlink", "mkdir", "makedirs", "rmdir", "fspath", "fdopen", "fsync", "close"},
    "sys": {"path", "executable", "argv", "exit", "stdout", "stderr"},
    "subprocess": {"run", "CalledProcessError", "TimeoutExpired"},
    "tempfile": {"TemporaryDirectory", "NamedTemporaryFile", "mkstemp", "mkdtemp"},
    "pathlib": {"Path", "PurePath"},
    "uuid": {"uuid4", "UUID"},
    "threading": {"Lock", "RLock", "Thread", "Barrier", "Event", "BrokenBarrierError"},
    "http.server": {"BaseHTTPRequestHandler", "HTTPServer", "ThreadingHTTPServer"},
    "urllib.parse": {"parse_qs", "parse_qsl", "urlparse", "urlsplit"},
}


def review_reasons(snapshot, *, proposed_source=None, guarded_cli=False):
    """Inspect all complete sources in the actual mounted copy."""
    local_test_modules = {
        path.stem for item in snapshot.manifest
        if (path := PurePosixPath(item["path"])).parent == PurePosixPath(".")
        and path.suffix == ".py" and path.stem.startswith("test_") and path.stem.isidentifier()
    }
    restricted_members = {**_RESTRICTED_MEMBERS, **(_CLI_MEMBERS if guarded_cli else {})}
    special_modules = set() if guarded_cli else {"os", "sys", "subprocess", "tempfile"}
    modules = _MODULES | restricted_members.keys() | {
        PurePosixPath(item["path"]).parts[0].removesuffix(".py")
        for item in snapshot.manifest if item["path"].endswith(".py")
    }
    scripts = {
        item["path"] for item in snapshot.manifest
        if item["path"].endswith(".py") and not item["path"].startswith("-")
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
            alias.asname or alias.name: restricted_members[alias.name]
            for node in ast.walk(tree) if isinstance(node, ast.Import)
            for alias in node.names if alias.name in restricted_members
        }
        parents = {child: parent for parent in ast.walk(tree)
                   for child in ast.iter_child_nodes(parent)}
        safe_modules = dict(_scoped_cli_uses(tree, parents, scripts))
        # Ignore only a bare, unused standard-library import. A reference to
        # the imported module, including dynamic loading, is reviewed normally.
        if (not any(isinstance(node, ast.Name) and node.id == "importlib" for node in parents)
                and not any(script == "importlib.py" or script.startswith("importlib/") for script in scripts)):
            safe_modules["importlib.util"] = set()
        scoped_uses = set().union(*safe_modules.values())
        if guarded_cli:
            clients={ast.unparse(target) for node in ast.walk(tree) if isinstance(node,ast.Assign) and isinstance(node.value,ast.Call) and isinstance(node.value.func,ast.Attribute) and node.value.func.attr=='test_client' for target in node.targets}
            scoped_uses.update(node for node in ast.walk(tree) if isinstance(node,ast.Attribute) and node.attr=='__exit__' and ast.unparse(node.value) in clients)
        if guarded_cli:
            local_modules = {PurePosixPath(script).stem for script in scripts}
            local_bindings = {alias.asname or alias.name:alias.name for n in ast.walk(tree) if isinstance(n,ast.Import) for alias in n.names if alias.name in local_modules}
            for member in ast.walk(tree):
                if isinstance(member,ast.Attribute) and isinstance(member.value,ast.Name) and member.value.id in ({"sys"} | {a.asname for n in ast.walk(tree) if isinstance(n,ast.Import) for a in n.names if a.name=="sys" and a.asname}) and member.attr=="path" and isinstance(member.ctx,ast.Store):
                    reasons.append(f"{path}: Replacing the guarded import path requires review (line {member.lineno})")
                if isinstance(member,ast.Call) and isinstance(member.func,ast.Attribute) and member.func.attr == "reload":
                    if not (isinstance(member.func.value,ast.Name) and member.func.value.id == "importlib" and len(member.args)==1 and not member.keywords and isinstance(member.args[0],ast.Name) and member.args[0].id in local_bindings):
                        reasons.append(f"{path}: Reload requires a statically imported snapshot module (line {member.lineno})")
                if isinstance(member, ast.Attribute) and member.attr in {"enable_load_extension", "load_extension", "set_authorizer"}:
                    reasons.append(f"{path}: SQLite extension or authorizer mutation requires review (line {member.lineno})")
                if isinstance(member, ast.Attribute) and member.attr in {"environ", "getenv"} and isinstance(member.value, ast.Name) and member.value.id == "os":
                    parent = parents.get(member)
                    key = parent.slice if isinstance(parent, ast.Subscript) else None
                    if isinstance(parent, ast.Call) and parent.func is member and parent.args: key=parent.args[0]
                    if isinstance(parent, ast.Attribute) and parent.attr in {"get", "pop"}:
                        call=parents.get(parent)
                        if isinstance(call,ast.Call) and call.args: key=call.args[0]
                    if not (isinstance(key,ast.Constant) and isinstance(key.value,str) and
                            (application_env_key(key.value) or key.value in {"HOST", "PORT"})):
                        reasons.append(f"{path}: Environment access requires a literal application database/testing key (line {member.lineno})")
        subprocess_call = next((
            node for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name) and node.func.value.id == "subprocess"
            and node.func not in scoped_uses
        ), None)
        if subprocess_call and (not guarded_cli or subprocess_call.func.attr != "run"
                                or any(arg.arg in {None, "shell", "env", "executable", "preexec_fn"}
                                       for arg in subprocess_call.keywords)):
            detail = "shell option" if any(arg.arg == "shell" for arg in subprocess_call.keywords) else (
                "only a fixed Python entry point and literal or scoped temporary arguments can run automatically"
            )
            reasons.append(f"{path}：subprocess.{subprocess_call.func.attr} requires review: "
                           f"{detail} (line {subprocess_call.lineno})")
            continue
        declarations = _literal_name_declarations(tree, "__all__")
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                declarations.update(_literal_name_declarations(node, "__slots__"))
        for node in ast.walk(tree):
            if node in declarations or node in scoped_uses:
                continue
            reason = None
            if isinstance(node, ast.Import):
                unapproved = [
                    alias.name for alias in node.names
                    if (alias.name not in modules or alias.name in special_modules)
                    and not (alias.name in safe_modules and alias.asname is None)
                ]
                if unapproved:
                    reason = "Module requires review: " + ", ".join(unapproved)
            elif isinstance(node, ast.ImportFrom):
                if node.level or node.module not in modules or node.module in special_modules or any(
                    alias.name == "*" or alias.name.startswith("_") or alias.name in _ATTRIBUTES
                    or (node.module in restricted_members
                        and alias.name not in restricted_members[node.module])
                    for alias in node.names
                ):
                    reason = f"Import requires review: {node.module or '.'}"
            elif isinstance(node, ast.Name) and (
                node.id in _NAMES or (node.id.startswith("__") and node.id != "__name__")
            ) and not _reads_exports(node, parents.get(node)) and not (
                guarded_cli and node.id in {"open", "__file__"} and isinstance(node.ctx, ast.Load)
            ):
                reason = f"Name requires review: {node.id}"
            elif isinstance(node, ast.Name) and node.id in restricted and not (
                isinstance(parents.get(node), ast.Attribute) and parents[node].value is node
            ):
                reason = "传递了需要人工检查的模块对象"
            elif isinstance(node, ast.Attribute) and (
                (node.attr.startswith("_") and node.attr != "__name__"
                    and not (node.attr == "__doc__" and isinstance(node.ctx, ast.Load))
                    and not (guarded_cli and not node.attr.startswith("__")
                             and isinstance(node.value, ast.Name) and node.value.id == "self")
                    and not _local_private_member(node, parents)
                    and not _parent_init_call(node, parents))
                or (node.attr in _ATTRIBUTES and not _plain_literal_format(node)
                    and not _loads_local_test(node, parents.get(node), local_test_modules))
                or (isinstance(node.value, ast.Name) and node.value.id in restricted
                    and node.attr not in restricted[node.value.id])
            ):
                reason = f"Member requires review: {node.attr}"
            if reason:
                reasons.append(f"{path}：{reason} (line {node.lineno})")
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
