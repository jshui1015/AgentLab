"""Trusted container entry point for scoped Python CLI tests."""
import os
import re
from pathlib import Path
import runpy
import subprocess
import sys


def main():
    mode, entry, *args = sys.argv[1:]
    workspace = Path("/workspace")
    temporary = Path("/tmp")
    launcher = str(Path(__file__).resolve())
    real_run = subprocess.run
    expected_launch = None

    def script_path(value):
        path = Path(value).resolve()
        if not path.is_relative_to(workspace) or path.suffix != ".py" or not path.is_file():
            raise PermissionError("Scoped CLI execution requires a Python file in the read-only snapshot")
        return str(path)

    def check_path(value, dir_fd=-1):
        if isinstance(value, int):
            value = os.readlink(f"/proc/self/fd/{value}")
        path = Path(os.fsdecode(value))
        if not path.is_absolute() and dir_fd not in (-1, None):
            path = Path(os.readlink(f"/proc/self/fd/{dir_fd}")) / path
        if not path.resolve().is_relative_to(temporary):
            raise PermissionError("Scoped CLI execution can only modify files in its private /tmp")

    def audit(event, values):
        if event == "open":
            path, _, flags = values
            if flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
                check_path(path)
        elif event == "sqlite3.connect":
            database = os.fsdecode(values[0])
            if database != ":memory:":
                if database.startswith("file:"):
                    raise PermissionError("SQLite URI connections require review")
                check_path(database)
        elif event in {"sqlite3.enable_load_extension", "sqlite3.load_extension"}:
            raise PermissionError("SQLite extensions require review")
        elif event in {"os.putenv", "os.unsetenv"}:
            key = os.fsdecode(values[0])
            if key in {"PYTEST_VERSION", "PYTEST_CURRENT_TEST"}:
                return
            if not (key in {"DATABASE", "DATABASE_PATH", "TESTING"} or re.fullmatch(r"[A-Z][A-Z0-9_]*_(?:DB|DB_PATH|DATABASE|DATABASE_PATH|DATA_DIR|DATA_PATH)", key)):
                raise PermissionError("Only application database/testing environment keys are allowed")
            if event == "os.putenv" and key != "TESTING":
                value = os.fsdecode(values[1])
                if value != ":memory:": check_path(value)
        elif event == "os.chdir":
            path = Path(values[0]).resolve()
            if not (path.is_relative_to(workspace) or path.is_relative_to(temporary)):
                raise PermissionError("Test working directory must remain in snapshot or temporary storage")
        elif event == "os.rename":
            source, target, source_fd, target_fd = values
            check_path(source, source_fd)
            check_path(target, target_fd)
        elif event in {"os.remove", "os.rmdir"}:
            check_path(*values)
        elif event == "os.mkdir":
            check_path(values[0], values[2])
        elif event == "os.chmod":
            check_path(values[0], values[2])
        elif event == "subprocess.Popen":
            executable, argv, cwd, env = values
            if (expected_launch is None or executable != sys.executable
                    or (tuple(argv), cwd) != expected_launch or env is not None):
                raise PermissionError("Scoped CLI execution rejected an unapproved process")
        elif event == "os.posix_spawn" and expected_launch is not None:
            executable, argv, _ = values
            if executable != sys.executable or tuple(argv) != expected_launch[0]:
                raise PermissionError("Scoped CLI execution rejected an unapproved spawn")
        elif event == "os.kill" and expected_launch is not None:
            # subprocess.run may terminate its own child on timeout.
            return
        elif (event.startswith(("ctypes.", "socket."))
              or event in {"os.exec", "os.posix_spawn", "os.system", "os.fork", "os.forkpty",
                           "os.kill", "os.killpg", "os.chdir", "os.link", "os.symlink",
                           "os.chown", "os.truncate", "os.utime", "os.setxattr", "os.removexattr"}):
            raise PermissionError(f"Scoped CLI execution rejected {event}")

    def run(argv, **kwargs):
        nonlocal expected_launch
        options = {"capture_output", "check", "text", "encoding", "errors", "timeout", "input", "cwd"}
        if (mode != "test" or not isinstance(argv, (list, tuple)) or len(argv) < 2
                or not all(isinstance(item, str) for item in argv)
                or argv[0] != sys.executable or set(kwargs) - options):
            raise PermissionError("Only a snapshot Python CLI may be launched with scoped subprocess.run")
        command = (sys.executable, "-I", "-S", "-B", "-X", "utf8", launcher,
                   "child", script_path(argv[1]), *argv[2:])
        cwd = kwargs.get("cwd")
        if cwd is not None:
            directory = Path(cwd).resolve()
            if (not directory.is_dir()
                    or not (directory.is_relative_to(workspace) or directory.is_relative_to(temporary))):
                raise PermissionError("Scoped CLI working directory must be inside /workspace or /tmp")
            cwd = str(directory)
            kwargs["cwd"] = cwd
        expected_launch = (command, cwd)
        try:
            return real_run(command, **kwargs)
        finally:
            expected_launch = None

    entry = script_path(entry)
    # Add installed packages without executing site hooks or workspace .pth files.
    import sysconfig
    sys.path.extend(dict.fromkeys([sysconfig.get_path("purelib"), sysconfig.get_path("platlib")]))
    trusted_paths = {str(Path(value).resolve()) for value in sys.path if value}
    class SnapshotImportPath(list):
        def validate(self, values):
            for value in values:
                path = Path(value).resolve()
                if str(path) not in trusted_paths and not path.is_relative_to(workspace):
                    raise PermissionError("Import paths must remain in snapshot or trusted interpreter directories")
        def insert(self, index, value):
            self.validate([value]); return super().insert(index, value)
        def append(self, value):
            self.validate([value]); return super().append(value)
        def extend(self, values):
            values=list(values); self.validate(values); return super().extend(values)
        def __setitem__(self, index, value):
            self.validate(value if isinstance(index,slice) else [value]); return super().__setitem__(index,value)
        def __iadd__(self, values):
            self.extend(values); return self
    sys.path = SnapshotImportPath(sys.path)
    # Reload may only execute a module from the immutable delivery snapshot.
    import importlib
    real_reload = importlib.reload
    def reload_local(module):
        file = getattr(module, "__file__", None)
        if file is None or not Path(file).resolve().is_relative_to(workspace):
            raise PermissionError("Reload is limited to snapshot modules")
        return real_reload(module)
    importlib.reload = reload_local
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    sys.addaudithook(audit)
    subprocess.run = run
    sys.argv = [entry, *args]
    sys.path[:0] = list(dict.fromkeys((str(Path(entry).parent), str(workspace))))
    def launch_suite(target):
        nonlocal expected_launch
        command=(sys.executable,"-I","-S","-B","-X","utf8",launcher,"suite",script_path(target))
        expected_launch=(command,None)
        try:return real_run(command,capture_output=True,text=True,timeout=25)
        finally:expected_launch=None
    worker=runpy.run_path('/agentlab-test-runner.py')
    worker['run'](entry,mode=mode,launch_suite=launch_suite)


if __name__ == "__main__":
    main()
