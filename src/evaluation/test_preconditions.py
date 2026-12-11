"""Conservative checks for discarded HTTP/CLI fixture outcomes; no business keywords."""
import ast
import hashlib
import json
from pathlib import PurePosixPath

PREFIX='TEST_PRECONDITION_UNCHECKED: '
RULE='Before testing derived results, assert that every fixture mutation succeeded. Check HTTP status and returned identifiers, or CLI returncode/check=True. For intentionally invalid requests, assert the expected rejection. Use the matching test framework, never wrap pytest fixtures in FunctionTestCase, and create a separate Flask client in each concurrent worker. If setup fails or is unverified, repair the test first; do not attribute it to business code.'

def _name(node):
    return ast.unparse(node)

def _mutation(call):
    if not isinstance(call,ast.Call):return None
    name=_name(call.func)
    if isinstance(call.func,ast.Attribute) and call.func.attr in {'post','put','patch','delete'}:
        receiver=_name(call.func.value)
        if receiver in {'self.client','client','requests','session'}:return 'http'
    if name=='subprocess.run':return 'cli'
    return None

def _checked_call(call):
    return _mutation(call)=='cli' and any(k.arg=='check' and isinstance(k.value,ast.Constant) and k.value.value is True for k in call.keywords)

def _guard(statement,variables,kind,defaults=None):
    if not isinstance(statement,(ast.Expr,ast.Assert)):return False
    value=statement.value if isinstance(statement,ast.Expr) else statement.test
    if isinstance(value,ast.Call) and isinstance(value.func,ast.Attribute):
        if value.func.attr in {'raise_for_status','check_returncode'} and isinstance(value.func.value,ast.Name) and value.func.value.id in variables:
            return value.func.attr==('raise_for_status' if kind=='http' else 'check_returncode')
        if value.func.attr not in {'assertEqual','assertIn'} or len(value.args)<2:return False
        actual,expected=value.args[:2]
        if isinstance(expected,ast.Attribute):actual,expected=expected,actual
    elif isinstance(value,ast.Compare) and len(value.ops)==1 and isinstance(value.ops[0],(ast.Eq,ast.In)):
        actual,expected=value.left,value.comparators[0]
    else:return False
    if not isinstance(actual,ast.Attribute) or not isinstance(actual.value,ast.Name) or actual.value.id not in variables:return False
    if actual.attr!=('status_code' if kind=='http' else 'returncode'):return False
    if isinstance(expected,ast.Name):expected=(defaults or {}).get(expected.id,expected)
    values=[expected] if isinstance(expected,ast.Constant) else expected.elts if isinstance(expected,(ast.Tuple,ast.List,ast.Set)) else []
    return bool(values) and all(isinstance(v,ast.Constant) and type(v.value) is int and (200<=v.value<400 if kind=='http' else v.value==0) for v in values)

def _helper_checked(function):
    defaults={arg.arg:value for arg,value in zip(function.args.args[-len(function.args.defaults):],function.args.defaults)} if function.args.defaults else {}
    calls=[n for n in ast.walk(function) if isinstance(n,ast.Call) and _mutation(n)]
    if not calls:return True
    for call in calls:
        if _checked_call(call):continue
        variables=set()
        for statement in function.body:
            if isinstance(statement,ast.Assign) and statement.value is call:
                variables.update(t.id for t in statement.targets if isinstance(t,ast.Name))
        guards=[s for s in function.body if s.lineno>call.lineno and _guard(s,variables,_mutation(call),defaults)]
        if not guards:return False
        line=min(s.lineno for s in guards)
        if any(isinstance(n,ast.Return) and n.lineno<line for n in ast.walk(function)):return False
    return True

def analyze(source,path='test.py'):
    try:tree=ast.parse(source)
    except (SyntaxError,ValueError,RecursionError):return []  # Syntax is checked by normal execution.
    aliases={}
    functions={}
    for node in tree.body:
        if isinstance(node,ast.Import):
            for item in node.names:
                if item.asname and item.name in {'subprocess','requests'}:aliases[item.asname]=item.name
        elif isinstance(node,ast.ImportFrom) and node.module in {'subprocess','requests'}:
            for item in node.names:functions[item.asname or item.name]=(node.module,item.name)
    for node in ast.walk(tree):
        if isinstance(node,ast.Name) and node.id in aliases:node.id=aliases[node.id]
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in functions:
            module,member=functions[node.func.id];node.func=ast.Attribute(value=ast.Name(id=module,ctx=ast.Load()),attr=member,ctx=ast.Load())
    issues=[]
    parents={c:n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)}
    def issue(node,rule):
        issues.append({'file':path,'line':node.lineno,'operation':ast.unparse(node)[:100],'rule':rule,'source_sha256':hashlib.sha256(source.encode()).hexdigest()})
    # A pytest fixture cannot be supplied by unittest.FunctionTestCase.
    for call in ast.walk(tree):
        if isinstance(call,ast.Call) and isinstance(call.func,ast.Attribute) and call.func.attr=='FunctionTestCase' and any(isinstance(n,ast.Import) and any(a.name=='pytest' for a in n.names) or isinstance(n,ast.ImportFrom) and n.module=='pytest' for n in ast.walk(tree)):
            issue(call,'function_testcase_cannot_supply_pytest_fixtures_use_matching_runner')
    # Track direct Thread targets (including local worker functions).
    functions_by_name={n.name:n for n in ast.walk(tree) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
    shared_clients=set()
    has_flask_client=any(isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=="test_client" for n in ast.walk(tree))
    for n in ast.walk(tree):
        if isinstance(n,ast.Assign) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Attribute) and n.value.func.attr=='test_client':
            shared_clients.update(ast.unparse(t) for t in n.targets)
        if isinstance(n,ast.FunctionDef) and has_flask_client:shared_clients.update(a.arg for a in n.args.args if 'client' in a.arg)
    for call in ast.walk(tree):
        if not (isinstance(call,ast.Call) and isinstance(call.func,ast.Attribute) and call.func.attr=='Thread'):continue
        target=next((k.value for k in call.keywords if k.arg=='target'),None)
        worker=functions_by_name.get(target.id) if isinstance(target,ast.Name) else None
        if worker is None:continue
        own={t.id for n in ast.walk(worker) if isinstance(n,ast.Assign) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Attribute) and n.value.func.attr=='test_client' for t in n.targets if isinstance(t,ast.Name)}
        captured={n.id for n in ast.walk(worker) if isinstance(n,ast.Name) and isinstance(n.ctx,ast.Load)}
        # Worker must not close over a client fixture or self.client.
        bad=(captured & shared_clients)-own
        if any(isinstance(n,ast.Attribute) and ast.unparse(n) in shared_clients for n in ast.walk(worker)):bad.add('shared client')
        for k in call.keywords:
            if k.arg in {'args','kwargs'} and any(isinstance(n,ast.Name) and n.id in shared_clients or isinstance(n,ast.Attribute) and ast.unparse(n) in shared_clients for n in ast.walk(k.value)):bad.add('client argument')
        if bad:issue(call,'concurrent_workers_require_separate_flask_clients')
    for owner in [tree,*[n for n in ast.walk(tree) if isinstance(n,ast.ClassDef)]]:
        methods={n.name:n for n in owner.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
        unchecked={name for name,fn in methods.items() if not _helper_checked(fn)}
        for fn in methods.values():
            for statement in ast.walk(fn):
                if not isinstance(statement,ast.Expr) or not isinstance(statement.value,ast.Call):continue
                call=statement.value
                direct=_mutation(call) and not _checked_call(call)
                helper=isinstance(call.func,ast.Attribute) and isinstance(call.func.value,ast.Name) and call.func.value.id=='self' and call.func.attr in unchecked
                local=isinstance(call.func,ast.Name) and call.func.id in unchecked
                if direct or helper or local:
                    issues.append({'file':path,'line':statement.lineno,'operation':_name(call.func),'rule':'discarded_fixture_outcome','source_sha256':hashlib.sha256(source.encode()).hexdigest()})
    return issues

def inspect(files,entry):
    """Inspect the entry and statically imported local tests, excluding unused history."""
    from src.sandbox.execution_snapshot import is_test_entry
    pending=[entry];seen=set();issues=[]
    while pending and len(seen)<256:
        path=pending.pop()
        if path in seen:continue
        seen.add(path);read=files.read_file(path)
        if not read.success:continue
        source=read.output
        if is_test_entry(path):issues.extend(analyze(source,path))
        try:tree=ast.parse(source)
        except (SyntaxError,ValueError,RecursionError):continue
        if path == entry and any(isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name.startswith('test_') for n in tree.body) and not any(isinstance(n,ast.Call) and ast.unparse(n.func) in {'pytest.main','unittest.main'} for n in ast.walk(tree)) and not any(isinstance(n,ast.Import) and any(a.name=='pytest' for a in n.names) or isinstance(n,ast.ImportFrom) and n.module=='pytest' for n in ast.walk(tree)):
            issues.append({'file':path,'line':1,'operation':'python test entry','rule':'test_functions_have_no_runner','source_sha256':hashlib.sha256(source.encode()).hexdigest()})
        imports={alias.asname or alias.name:alias.name for n in ast.walk(tree) if isinstance(n,ast.Import) for alias in n.names}
        wrappers=[n for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='FunctionTestCase']
        if wrappers:
            for module in imports.values():
                imported=files.read_file(module.replace('.','/')+'.py')
                if not imported.success:continue
                try:body=ast.parse(imported.output)
                except SyntaxError:continue
                if any(isinstance(n,ast.Import) and any(a.name=='pytest' for a in n.names) or isinstance(n,ast.ImportFrom) and n.module=='pytest' for n in ast.walk(body)):
                    issues.append({'file':path,'line':wrappers[0].lineno,'operation':'FunctionTestCase','rule':'pytest_fixtures_require_matching_runner','source_sha256':hashlib.sha256(source.encode()).hexdigest()})
        for call in ast.walk(tree):
            if not (isinstance(call,ast.Call) and isinstance(call.func,ast.Attribute) and call.func.attr == 'loadTestsFromModule' and call.args and isinstance(call.args[0],ast.Name)):continue
            module=imports.get(call.args[0].id)
            if not module:continue
            target=files.read_file(module.replace('.','/')+'.py')
            if not target.success:continue
            try:loaded=ast.parse(target.output)
            except SyntaxError:continue
            functions=any(isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name.startswith('test_') for n in loaded.body)
            cases=any(isinstance(n,ast.ClassDef) and any(ast.unparse(b).endswith('TestCase') for b in n.bases) for n in loaded.body)
            if functions and not cases:
                issues.append({'file':path,'line':call.lineno,'operation':'loadTestsFromModule','rule':'pytest_functions_require_pytest_runner','source_sha256':hashlib.sha256(source.encode()).hexdigest()})
        for node in ast.walk(tree):
            names=[n.name for n in node.names] if isinstance(node,ast.Import) else ([node.module or '']+[(node.module+'.' if node.module else '')+n.name for n in node.names]) if isinstance(node,ast.ImportFrom) else []
            if isinstance(node,ast.ImportFrom) and not node.module:names=[n.name for n in node.names]
            for name in names:
                module=name.replace('.','/')+'.py'
                for candidate in (str(PurePosixPath(path).parent/module),module):
                    if candidate not in seen and files.read_file(candidate).success:pending.append(candidate)
    return issues

def feedback(issues):
    return PREFIX+json.dumps(issues[:12],ensure_ascii=False)+'\n'+RULE

def unresolved(events):
    latest={}
    for event in events:
        if event.get('action')=='run_python':latest[event.get('arguments',{}).get('path')]=event
    return next((e['result']['error'] for e in latest.values() if (e.get('result') or {}).get('error','').startswith(PREFIX)),None)
