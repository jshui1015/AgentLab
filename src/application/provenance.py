"""Identify the actual local source tree; a dirty tree is never a frozen commit."""
import hashlib
from pathlib import Path
import subprocess


def capture_provenance(root, task_path=None):
    root = Path(root)
    def git(*args):
        try:
            result = subprocess.run(['git', '-C', str(root), *args], capture_output=True, text=True, timeout=5)
            return result.stdout.strip() if result.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            return None
    files = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted((root / 'src').rglob('*.py')) if p.is_file()}
    source_hash = hashlib.sha256(''.join(f'{name}:{digest}\n' for name, digest in files.items()).encode()).hexdigest()
    dirty = git('status', '--porcelain')
    return {'git_commit_sha': git('rev-parse', 'HEAD'), 'git_dirty': None if dirty is None else bool(dirty),
            'source_tree_sha256': source_hash, 'source_files': files,
            'task_sha256': hashlib.sha256(Path(task_path).read_bytes()).hexdigest() if task_path else None}
