"""Reveal verified local deliverables in Finder or Windows Explorer, without executing them."""
import ipaddress
import json
import os
from pathlib import Path
import subprocess
import sys

from src.evaluation.validation_summary import verified
from src.application import runs
from src.application.workspace import _file

def _local_client(host):
    try:
        return ipaddress.ip_address(host or "").is_loopback
    except ValueError:
        return False

def _verified_root(run_id):
    root = runs.get_run_workspace(run_id)
    if not verified(runs.get_run_status(run_id)):
        raise ValueError("Local delivery actions are available after the task completes.")
    saved = runs.read_run_checkpoint(run_id)
    if not saved or not isinstance(saved.get("metadata",{}).get("task"),dict):
        raise ValueError("No saved delivery manifest is available.")
    return root, saved["metadata"]["task"].get("output_files",())

def _selected_path(run_id, root, outputs, selected):
    try:
        value = json.loads(selected)
    except (ValueError,TypeError):
        raise ValueError("Select a verified deliverable first.") from None
    if (not isinstance(value,list) or len(value)!=5 or value[:4]!=[run_id,"Verified","",""]
            or not isinstance(value[4],str) or value[4] not in outputs):
        raise ValueError("Only verified deliverables from the current task can be revealed.")
    path = _file(root,root,value[4])
    if path is None:
        raise ValueError("The delivered file is missing or outside the task workspace.")
    return path

def availability(run_id, selected=None):
    if sys.platform not in ("win32", "darwin") or not run_id:
        return False,False
    try:
        root,outputs=_verified_root(run_id)
    except (ValueError,OSError):
        return False,False
    try:
        _selected_path(run_id,root,outputs,selected)
        return True,True
    except ValueError:
        return True,False

def reveal_delivery(run_id, selected=None, *, client_host=None, folder=False):
    if not _local_client(client_host):
        raise ValueError("Opening local delivery folders is available only from this computer.")
    if sys.platform not in ("win32", "darwin"):
        raise ValueError("Local folder opening is currently supported on macOS and Windows.")
    root,outputs=_verified_root(run_id)
    target = root if folder else _selected_path(run_id,root,outputs,selected)
    if sys.platform == "darwin":
        command = ["/usr/bin/open", str(root)] if folder else ["/usr/bin/open", "-R", str(target)]
        subprocess.Popen(command, shell=False, close_fds=True)
        return "Opened the task output folder." if folder else f"Selected {target.name} in Finder."
    explorer = Path(os.environ.get("SystemRoot",r"C:\Windows")) / "explorer.exe"
    command=[str(explorer),str(target)] if folder else [str(explorer),"/select,",str(target)]
    subprocess.Popen(command,shell=False,close_fds=True)
    return "Opened the task output folder." if folder else f"Selected {target.name} in File Explorer."
