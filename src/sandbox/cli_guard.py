"""Trusted container entry point for scoped Python CLI tests."""
import os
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
    sys.addaudithook(audit)
    subprocess.run = run
    sys.argv = [entry, *args]
    sys.path[:0] = list(dict.fromkeys((str(Path(entry).parent), str(workspace))))
    runpy.run_path(entry, run_name="__main__")


if __name__ == "__main__":
    main()
