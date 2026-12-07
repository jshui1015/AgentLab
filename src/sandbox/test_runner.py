"""Trusted test collection for both risk-cleared and explicitly approved snapshots."""
import ast
import importlib.util
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from contextlib import contextmanager


def run(entry, *, mode='test', launch_suite=None):
    entry=str(Path(entry).resolve())
    workspace=Path('/workspace')
    import sysconfig
    for value in [str(workspace),str(Path(entry).parent),sysconfig.get_path('purelib'),sysconfig.get_path('platlib')]:
        if value not in sys.path:sys.path.insert(0,value)
    if os.environ.get('PYTEST_DISABLE_PLUGIN_AUTOLOAD')!='1':os.environ['PYTEST_DISABLE_PLUGIN_AUTOLOAD']='1'
    if mode!='child':sys.argv=[entry]
    thread_violations=[]
    pytest_outcomes=[]
    def check_threads():
        if thread_violations:raise RuntimeError(thread_violations[0])
    # Flask test clients own request-context stacks and must not cross threads.
    try:
        from flask.testing import FlaskClient
    except ImportError:
        pass
    else:
        import threading
        original_init=FlaskClient.__init__;original_open=FlaskClient.open
        def client_init(self,*args,**kwargs):
            original_init(self,*args,**kwargs);self._agentlab_owner=threading.current_thread()
        def client_open(self,*args,**kwargs):
            if self._agentlab_owner is not threading.current_thread():
                message='CONCURRENT_CLIENT_SHARED: create a Flask test client in each worker'
                thread_violations.append(message)
                raise RuntimeError(message)
            return original_open(self,*args,**kwargs)
        FlaskClient.__init__=client_init;FlaskClient.open=client_open
    source=Path(entry).read_text(encoding='utf-8-sig')
    tree=ast.parse(source)
    pytest_style=any(isinstance(n,ast.Import) and any(a.name=='pytest' for a in n.names)
                     or isinstance(n,ast.ImportFrom) and n.module=='pytest' for n in ast.walk(tree))
    if pytest_style:
        import pytest
        original_pytest=pytest.main
        def checked_pytest(args=None,plugins=None):
            options=list(args or [])+['-q','-s','-p','no:cacheprovider','-o','log_file=/tmp/agentlab-pytest.log',
                                     '--basetemp','/tmp/agentlab-pytest']
            code=original_pytest(options,plugins=plugins)
            pytest_outcomes.append(int(code));check_threads()
            if int(code)==5:raise RuntimeError('ZERO_TESTS_COLLECTED: pytest collected no tests')
            return code
        pytest.main=checked_pytest
        explicit=any(isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='main' and isinstance(n.func.value,ast.Name) and n.func.value.id=='pytest' for n in ast.walk(tree))
        test_defs=any(isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name.startswith('test_') for n in ast.walk(tree))
        if test_defs or not explicit:raise SystemExit(checked_pytest([entry]))
    outcomes=[]
    original_run=unittest.TextTestRunner.run
    original_load=unittest.TestLoader.loadTestsFromModule
    def checked_run(self,test):
        if test.countTestCases()==0:raise RuntimeError('ZERO_TESTS_COLLECTED: unittest collected no tests')
        result=original_run(self,test);outcomes.append(result);return result
    unittest.TextTestRunner.run=checked_run
    def launch(target):
        if launch_suite is not None:return launch_suite(target)
        return subprocess.run([sys.executable,'-I','-S','-B','-X','utf8',__file__,'suite',target],
                              capture_output=True,text=True,timeout=25)
    def load(self,module,*args,**kwargs):
        file=getattr(module,'__file__',None)
        if mode!='test' or not file or Path(file).resolve()==Path(entry) or not Path(file).resolve().is_relative_to(workspace):
            return original_load(self,module,*args,**kwargs)
        class Delivered(unittest.TestCase):
            def runTest(self):
                result=launch(str(Path(file).resolve()))
                print('ISOLATED_DELIVERED_SUITE: '+str(file))
                print(result.stdout,end='');print(result.stderr,end='')
                self.assertEqual(result.returncode,0,'Isolated delivered suite failed: '+result.stderr[-4000:])
        return unittest.TestSuite([Delivered()])
    unittest.TestLoader.loadTestsFromModule=load
    import builtins
    original_import=builtins.__import__
    def lazy_import(name,globals=None,locals=None,fromlist=(),level=0):
        if mode=='test' and level==0 and not fromlist and '.' not in name and name.startswith('test_'):
            file=workspace/(name+'.py')
            if file.is_file() and file.resolve()!=Path(entry):
                module=types.ModuleType(name);module.__file__=str(file);return module
        return original_import(name,globals,locals,fromlist,level)
    builtins.__import__=lazy_import
    # spec.loader.exec_module runs module top-level code before unittest's
    # loader can isolate it. Defer delivered test modules at this earlier boundary.
    import importlib.machinery
    original_exec_module=importlib.machinery.SourceFileLoader.exec_module
    def isolated_exec_module(loader,module):
        file=Path(getattr(module,'__file__','') or loader.path).resolve()
        if (mode=='test' and file!=Path(entry) and file.is_relative_to(workspace)
                and (file.name.startswith('test_') or file.name.endswith('_test.py'))):
            module.__file__=str(file)
            return
        return original_exec_module(loader,module)
    importlib.machinery.SourceFileLoader.exec_module=isolated_exec_module
    @contextmanager
    def execute_module(path,name):
        # unittest resolves module fixtures through sys.modules. Keep the exact
        # executing dictionary alive through collection, execution and cleanup.
        spec=importlib.util.spec_from_file_location(name,path)
        module=importlib.util.module_from_spec(spec)
        previous=sys.modules.get(name)
        sys.modules[name]=module
        try:
            try:spec.loader.exec_module(module)
            except SystemExit as exc:
                if exc.code not in (None,0):raise
            yield module
        finally:
            if previous is None:sys.modules.pop(name,None)
            else:sys.modules[name]=previous
    if mode=='suite':
        with tempfile.TemporaryDirectory(prefix='agentlab-suite-') as folder:
            for key in list(os.environ):
                if key in {'DATABASE','DATABASE_PATH'} or re.fullmatch(r'[A-Z][A-Z0-9_]*_(?:DB|DB_PATH|DATABASE|DATABASE_PATH|DATA_DIR|DATA_PATH)',key):
                    os.environ[key]=str(Path(folder)/(key.lower() if key.endswith('_DIR') else key.lower()+'.db'))
                    if key.endswith('_DIR'):Path(os.environ[key]).mkdir(exist_ok=True)
            with execute_module(entry,'__agentlab_delivered_suite__') as module:
                if not outcomes:unittest.TextTestRunner(verbosity=1).run(original_load(unittest.TestLoader(),module))
    else:
        with execute_module(entry,'__main__') as module:
            if not outcomes and not pytest_outcomes:
                suite=original_load(unittest.TestLoader(),module)
                if suite.countTestCases():unittest.TextTestRunner(verbosity=1).run(suite)
                elif all(isinstance(n,(ast.Import,ast.ImportFrom,ast.FunctionDef,ast.ClassDef)) or isinstance(n,ast.Expr) and isinstance(n.value,ast.Constant) for n in tree.body):
                    raise RuntimeError('ZERO_TESTS_COLLECTED: no executed tests or smoke assertions')
    check_threads()
    if any(not result.wasSuccessful() for result in outcomes) or any(code!=0 for code in pytest_outcomes):raise SystemExit(1)

if __name__=='__main__':
    run(sys.argv[2],mode=sys.argv[1])
