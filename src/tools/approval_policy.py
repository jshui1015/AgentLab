"""Runtime target inspection. It never mutates files, Git index or history."""
import hashlib
import json
import os
from pathlib import Path

from src.orchestration.models import Action
from src.tools.git import _safe_git_value


def file_digest(path):
    if not path.exists():
        return None
    if not path.is_file() or path.is_symlink():
        raise ValueError('审批目标必须是普通文件')
    digest=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(65536),b''):
            digest.update(block)
    return digest.hexdigest()


def inspect_action(executor, action, arguments, *, review_findings=None):
    """Return a runtime-bound action and whether human approval is required."""
    name=action.name
    if name=='run_python':
        outputs = executor.python_writable_outputs(arguments["path"])
        for output in outputs:
            executor.files._ensure_writable(executor.files.resolve_path(output))
        from src.sandbox.execution_snapshot import ExecutionSnapshot
        from src.sandbox.python_review import review_reasons
        snapshot = ExecutionSnapshot(executor.workspace, arguments["path"], executor.runner, outputs,
                                     context=executor._execution_context, phase=executor.execution_phase)
        try:
            reasons = snapshot.review_findings if snapshot.review_findings is not None else review_reasons(snapshot)
            if os.environ.get("AGENTLAB_PYTHON_APPROVAL", "risk") != "risk":
                reasons.insert(0, "当前配置要求人工审批每次 Python 执行")
            if review_findings is not None:
                review_findings.extend(reasons)
            return bind(action, snapshot.binding), bool(reasons)
        finally:
            snapshot.close()
    if name in {'read_file','write_file','update_file','delete_file','run_python'}:
        path=executor.files.resolve_path(arguments['path'])
        executor.files._check_extension(path)
        if name in {'write_file','update_file','delete_file'}:
            executor.files._ensure_writable(path)
            old=file_digest(path)
            if name!='write_file' and old is None:
                raise ValueError('目标文件不存在')
            if name == "write_file" or old is not None:
                binding={'policy':'file-change-v1','workspace':str(executor.workspace),
                         'target':str(path),'old_sha256':old,
                         'new_sha256':hashlib.sha256(arguments['content'].encode('utf-8')).hexdigest() if 'content' in arguments else None}
                return bind(action,binding),old is not None
        return action,False
    if name=='git_commit':
        if not arguments['message'].strip():
            raise ValueError('commit message不能为空')
        def git(args, optional=False):
            result=executor.git._run(args)
            if not result.success:
                if optional:
                    return None
                raise ValueError('无法检查Git审批目标：'+result.error)
            return result.output
        top=Path(git(['rev-parse','--show-toplevel'])).resolve()
        if top!=executor.workspace:
            raise ValueError('Git仓库必须是当前独立工作区，禁止回退父仓库')
        git_dir=Path(git(['rev-parse','--absolute-git-dir'])).resolve()
        selected=arguments['paths']
        staged=git(['diff','--cached','--name-only','-z'])
        paths=list(selected) if selected else [p for p in staged.split('\x00') if p]
        if not paths:
            raise ValueError('没有声明或暂存的拟提交文件')
        snapshots={}
        for relative in paths:
            _safe_git_value(relative,'提交路径')
            raw = executor.workspace / relative
            current = raw
            while current != executor.workspace:
                if current.is_symlink():
                    raise ValueError('提交路径不能经过符号链接')
                current = current.parent
            path=executor.files.resolve_path(relative)
            executor.files._check_extension(path)
            executor.files._ensure_writable(path)
            snapshots[relative]={"sha256":file_digest(path), "mode":path.stat().st_mode & 0o777 if path.exists() else None}
        binding={'policy':'git-commit-v1','workspace':str(top),'repository':str(git_dir),
                 'head':git(['rev-parse','--verify','HEAD'],optional=True),
                 'index_sha256':hashlib.sha256(git(['ls-files','--stage','-z']).encode()).hexdigest(),
                 'files':snapshots,'message':arguments['message']}
        return bind(action,binding),True
    return executor._push_approval_action(action,arguments),name=='git_push'


def bind(action,binding):
    return Action(action.name,{**action.arguments,'runtime_binding':json.dumps(binding,sort_keys=True,ensure_ascii=False,separators=(',',':'))})
