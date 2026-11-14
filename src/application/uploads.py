"""Validate UI uploads and turn them into message-scoped input grants."""
import os
from pathlib import Path
import shutil
import stat
from uuid import uuid4
from contextlib import contextmanager
from src.application import inputs


@contextmanager
def authorize_uploads(project_root, paths):
    if len(paths) > inputs.MAX_INPUT_FILES:
        raise ValueError('每条消息最多上传8个文件')
    root = Path(project_root).resolve()
    folder = root / 'tasks' / 'generated' / (uuid4().hex + '.uploads')
    folder.parent.mkdir(parents=True, exist_ok=True)
    if folder.parent.resolve() != folder.parent:
        raise ValueError('上传目录不安全')
    folder.mkdir()
    try:
        grants = []
        names = set()
        total = 0
        for value in paths:
            source = Path(value)
            name = source.name
            if source.suffix.lower() not in inputs.ALLOWED_SUFFIXES or name.startswith('.') or name.lower() in names:
                raise ValueError('上传仅支持不重名的 UTF-8 .txt、.md 文件')
            names.add(name.lower())
            flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
            with os.fdopen(os.open(source, flags), 'rb') as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    raise ValueError('上传必须是普通文件')
                data = stream.read(inputs.MAX_FILE_BYTES + 1)
            if len(data) > inputs.MAX_FILE_BYTES:
                raise ValueError('单文件不能超过1 MiB')
            try:
                data.decode('utf-8-sig')
            except UnicodeError as exc:
                raise ValueError('上传文件必须使用 UTF-8 编码') from exc
            if b'\x00' in data:
                raise ValueError('上传文件不能包含二进制内容')
            total += len(data)
            if total > inputs.MAX_TOTAL_BYTES:
                raise ValueError('输入总大小超过4 MiB限制')
            target = folder / name
            target.write_bytes(data)
            target.chmod(0o444)
            relative = target.relative_to(root).as_posix()
            # Destination is the user-visible filename, never the staging path.
            inputs.artifact_paths([name])
            grants.append(inputs.AuthorizedInput(root, relative, target, name, (folder,), len(data)))
        yield tuple(grants)
    finally:
        for path in folder.glob('*'):
            path.chmod(0o600)
        shutil.rmtree(folder)
