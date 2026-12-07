"""Bounded, private execution copies; manifests cover all mounted input bytes."""
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from src.tools.files import DEFAULT_ALLOWED_EXTENSIONS

ALLOWED=DEFAULT_ALLOWED_EXTENSIONS | {'.json','.csv'}
WRITABLE_OUTPUT_SUFFIXES={'.txt','.md','.json','.csv'}
# Browser assets are readable snapshot inputs. Python execution must not overwrite them.
READ_ONLY_OUTPUT_SUFFIXES={'.html','.css','.js'}
MAX_BYTES=8*1024*1024


def is_python_writable_output(path):
    return Path(path).suffix.lower() in WRITABLE_OUTPUT_SUFFIXES


def is_python_read_only_output(path):
    return Path(path).suffix.lower() in READ_ONLY_OUTPUT_SUFFIXES


def is_test_entry(entry):
    path = Path(entry)
    return path.suffix.lower() == ".py" and (
        path.name in {"test.py", "verify.py", "check.py"} or path.name.startswith(("test_", "check_", "verify_"))
        or path.name.endswith(("_test.py", "_tests.py"))
        or path.parts[0] in {"tests", "verification_tests"}
    )


class ExecutionSnapshot:
    def __init__(self, workspace, entry, runner, outputs=(), *, context=None, phase="coder"):
        self.workspace=Path(workspace).resolve()
        self.temp=tempfile.TemporaryDirectory(prefix='agentlab-approved-python-')
        temp_root=Path(self.temp.name).resolve()
        self.root=temp_root/'inputs';self.root.mkdir()
        self.output_root=temp_root/'outputs';self.output_root.mkdir()
        self.outputs=tuple(sorted(outputs))
        self.output_state={}
        self.manifest=[];size=0
        previews={}
        try:
            for source in sorted(self.workspace.rglob('*')):
                relative=source.relative_to(self.workspace)
                if relative.parts[0] in {'.git','__pycache__'} or '__pycache__' in relative.parts:
                    continue
                if source.is_symlink():
                    raise ValueError('执行快照不允许符号链接：'+str(relative))
                if source.is_dir(): continue
                if not source.is_file() or source.suffix.lower() not in ALLOWED:
                    raise ValueError('无法安全纳入执行快照：'+str(relative))
                with source.open("rb") as stream:
                    data=stream.read(MAX_BYTES-size+1)
                size+=len(data)
                if size>MAX_BYTES: raise ValueError('执行快照超过8MiB')
                if source.suffix.lower()=='.py':
                    text=data.decode('utf-8-sig')
                    previews[relative.as_posix()]={'content':text[:12000],'truncated':len(text)>12000}
                target=self.root/relative;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
                self.manifest.append({'path':relative.as_posix(),'size':len(data),'sha256':hashlib.sha256(data).hexdigest()})
                if len(self.manifest)>256: raise ValueError('执行快照超过256个文件')
            candidate=self.root/entry
            if not candidate.resolve().is_relative_to(self.root) or not candidate.is_file() or candidate.suffix.lower()!='.py':
                raise ValueError('执行入口必须是快照内Python文件')
            entry=candidate.resolve().relative_to(self.root).as_posix()
            for output in self.outputs:
                target=self.root/output
                if not target.resolve().is_relative_to(self.root) or not is_python_writable_output(output):
                    raise ValueError('只允许声明的数据/文档输出可写，不能将代码或目录设为可写')
                target.parent.mkdir(parents=True,exist_ok=True)
                destination=self.output_root/output;destination.parent.mkdir(parents=True,exist_ok=True)
                self.output_state[output]={'existed':target.exists(),
                    'sha256':hashlib.sha256(target.read_bytes() if target.exists() else b'').hexdigest()}
                if target.exists(): shutil.copyfile(target,destination)
                else:
                    target.touch();destination.touch()
                    self.manifest.append({'path':output,'size':0,'sha256':hashlib.sha256(b'').hexdigest()})
            self.manifest.sort(key=lambda item:item['path'])
            self.binding={'identity':{'task_id':context.task_id,'subtask_id':context.subtask_id,'agent_id':context.agent_id,'attempt':context.attempt},'phase':phase,'workspace':str(self.workspace),'entry':entry,'manifest':self.manifest,
                          'code_previews':previews,'writable_outputs':list(self.outputs),'output_state':self.output_state,'sandbox':runner.execution_config()}
            if is_test_entry(entry) and not self.outputs and os.environ.get("AGENTLAB_PYTHON_APPROVAL","risk") == "risk":
                self.binding['reuse_scope']={'version':1,'allowed_tools':sorted(getattr(context,'allowed_tools',None) or ())}
            from src.sandbox.runner import DockerRunner
            if is_test_entry(entry) and type(runner) is DockerRunner:
                worker=Path(__file__).with_name('test_runner.py')
                self.binding['test_runner_sha256']=hashlib.sha256(worker.read_bytes()).hexdigest()
            self.review_findings = None
            from src.sandbox.runner import DockerRunner
            from src.sandbox.python_review import review_reasons
            if not self.outputs and type(runner) is DockerRunner:
                self.review_findings = review_reasons(self)
                guarded_findings = review_reasons(self, guarded_cli=True) if is_test_entry(entry) else None
                if guarded_findings is not None:
                    self.review_findings = guarded_findings
                if guarded_findings == []:
                    guard = Path(__file__).with_name("cli_guard.py")
                    self.binding["cli_guard_sha256"] = hashlib.sha256(guard.read_bytes()).hexdigest()
                    self.review_findings = []
        except BaseException:
            self.close();raise

    def close(self):
        self.temp.cleanup()

    def digest(self):
        return hashlib.sha256(json.dumps(self.binding,sort_keys=True).encode()).hexdigest()

    def execute(self,runner):
        import copy
        pinned=copy.copy(runner)
        pinned.image=self.binding['sandbox']['image']
        worker=None
        if self.binding.get('test_runner_sha256'):
            worker=Path(__file__).with_name('test_runner.py')
            if hashlib.sha256(worker.read_bytes()).hexdigest()!=self.binding['test_runner_sha256']:
                raise ValueError('Trusted test runner changed after snapshot validation')
        if self.binding.get("cli_guard_sha256"):
            guard = Path(__file__).with_name("cli_guard.py")
            if hashlib.sha256(guard.read_bytes()).hexdigest() != self.binding["cli_guard_sha256"]:
                raise ValueError("The scoped CLI guard changed after snapshot validation")
            result = pinned.run_python(self.root, self.binding["entry"], output_root=self.output_root,
                                       cli_guard=guard,test_runner=worker)
        elif worker is not None:
            result=pinned.run_python(self.root,self.binding['entry'],output_root=self.output_root,outputs=self.outputs,test_runner=worker)
        else:
            result=pinned.run_snapshot(self.root,self.binding['entry'],self.output_root,self.outputs)
        if result.success:
            for output in self.outputs:
                source=self.output_root/output
                if source.is_symlink() or not source.is_file(): raise ValueError('非法执行产物')
                if hashlib.sha256(source.read_bytes()).hexdigest()==self.output_state[output]['sha256']:
                    continue  # Do not publish untouched placeholders or overwrite unchanged outputs.
                target=self.workspace/output
                if not target.resolve().is_relative_to(self.workspace): raise ValueError('产物回收越界')
                target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
        return result
