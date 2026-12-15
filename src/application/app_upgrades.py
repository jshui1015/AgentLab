"""Copy-on-upgrade data volumes with SQLite snapshots, schema checks, and rollback business verification."""
import hashlib
from html.parser import HTMLParser
import json
import re
import sqlite3
from pathlib import Path, PureWindowsPath


_SQLITE_SUFFIXES = frozenset({".db", ".sqlite", ".sqlite3"})
_TRACEBACK_MARKERS = ("Traceback (most recent call last):", "Internal Server Error", "sqlite3.OperationalError")
_HIDDEN_TAGS = frozenset({"script", "style", "noscript", "template", "head"})
_VOID_TAGS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
})
_CONTAINER_SNAPSHOT_SNIPPET = (
    "import sqlite3,hashlib,json as _json\n"
    "def _enc(v):\n"
    " if isinstance(v,(bytes,bytearray,memoryview)):\n"
    "  b=bytes(v);return {'__blob_sha256__':hashlib.sha256(b).hexdigest(),'len':len(b)}\n"
    " return v\n"
    "def _hash_cols(cur,tn,cols):\n"
    " col_sql=','.join('\"'+col+'\"' for col in cols)\n"
    " q=cur.execute('SELECT '+col_sql+' FROM \"'+tn+'\"')\n"
    " rh=[]\n"
    " while True:\n"
    "  batch=q.fetchmany(1000)\n"
    "  if not batch:break\n"
    "  for r in batch:\n"
    "   payload=_json.dumps([_enc(v) for v in r],ensure_ascii=False,separators=(',',':'))\n"
    "   rh.append(hashlib.sha256(payload.encode('utf-8')).hexdigest()[:16])\n"
    " rh.sort()\n"
    " return rh,hashlib.sha256('\\n'.join(rh).encode('utf-8')).hexdigest()\n"
    "exp_cols=globals().get('EXPECTED_COLS') or {}\n"
    "dbs={};tt=0;tr=0\n"
    "for p in sorted(root.rglob('*')):\n"
    " if p.is_file() and not p.is_symlink() and p.suffix.lower() in {'.db','.sqlite','.sqlite3'}:\n"
    "  rel=p.relative_to(root).as_posix()\n"
    "  try:\n"
    "   c=sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True,timeout=5)\n"
    "   ic=c.execute('PRAGMA integrity_check').fetchone()\n"
    "   ok=bool(ic and str(ic[0]).lower()=='ok');tbls={}\n"
    "   for (tn,) in c.execute(\"SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name\").fetchall():\n"
    "    cols=[r[1] for r in c.execute('PRAGMA table_info(\"'+tn+'\")').fetchall()]\n"
    "    cnt=int(c.execute('SELECT COUNT(*) FROM \"'+tn+'\"').fetchone()[0])\n"
    "    rh,digest=(_hash_cols(c,tn,cols) if cols else ([],None))\n"
    "    proj_cols=(exp_cols.get(rel) or {}).get(tn)\n"
    "    proj_rh=None\n"
    "    if proj_cols and all(col in cols for col in proj_cols):\n"
    "     proj_rh,_=_hash_cols(c,tn,proj_cols)\n"
    "    tbls[tn]={'columns':cols,'row_count':cnt,'content_sha256':digest,'row_hashes':rh,'projected_row_hashes':proj_rh};tt+=1;tr+=cnt\n"
    "   c.close();dbs[rel]={'integrity_ok':ok,'tables':tbls}\n"
    "  except Exception as e:\n"
    "   dbs[rel]={'integrity_ok':False,'error':str(e),'tables':{}}\n"
    "print('AGENTLAB_DATA_SNAPSHOT:'+_json.dumps({'databases':dbs,'total_tables':tt,'total_rows':tr},ensure_ascii=False))\n"
)


def _encode_cell(value):
    if isinstance(value, (bytes, bytearray, memoryview)):
        raw = bytes(value)
        return {"__blob_sha256__": hashlib.sha256(raw).hexdigest(), "len": len(raw)}
    return value


def _stream_row_hashes(conn, table_name, columns):
    """Stream all rows in 1000-row batches and return sorted 16-hex row hashes + table digest (zero plaintext)."""
    if not columns:
        return [], None
    col_sql = ",".join(f'"{col}"' for col in columns)
    cur = conn.execute(f'SELECT {col_sql} FROM "{table_name}"')
    hashes = []
    while True:
        batch = cur.fetchmany(1000)
        if not batch:
            break
        for row in batch:
            payload = json.dumps([_encode_cell(v) for v in row], ensure_ascii=False, separators=(",", ":"))
            hashes.append(hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16])
    hashes.sort()
    digest = hashlib.sha256("\n".join(hashes).encode("utf-8")).hexdigest()
    return hashes, digest


def _strip_row_hashes(snapshot):
    """Return a compact, PII-free summary snapshot suitable for persisting in state.json."""
    if not isinstance(snapshot, dict):
        return snapshot
    dbs = {}
    for db_name, info in (snapshot.get("databases") or {}).items():
        if not isinstance(info, dict):
            continue
        tables = {}
        for tname, tbl in (info.get("tables") or {}).items():
            if isinstance(tbl, dict):
                tables[tname] = {
                    "columns": tbl.get("columns") or [],
                    "row_count": tbl.get("row_count", 0),
                    "content_sha256": tbl.get("content_sha256"),
                }
        dbs[db_name] = {k: v for k, v in info.items() if k != "tables"} | {"tables": tables}
    return {**snapshot, "databases": dbs}


def _hidden_css_selectors(html_body: str):
    """Extract simple and tag-qualified class/id selectors hidden via display:none or visibility:hidden."""
    hidden_classes, hidden_ids = set(), set()
    hidden_tag_classes, hidden_tag_ids = set(), set()
    for style_block in re.findall(r"<style\b[^>]*>([\s\S]*?)</style>", html_body, re.I):
        cleaned = re.sub(r"/\*[\s\S]*?\*/", "", style_block)
        for selector_group, decls in re.findall(r"([^{}@;]+)\{([^{}]+)\}", cleaned):
            if not re.search(r"\b(?:display\s*:\s*none|visibility\s*:\s*hidden)\b", decls, re.I):
                continue
            for sel in selector_group.split(","):
                sel = sel.strip()
                m_cls = re.fullmatch(r"([A-Za-z][A-Za-z0-9]*)?\.([A-Za-z0-9_-]+)", sel)
                if m_cls:
                    tag_part, cls_part = m_cls.group(1), m_cls.group(2)
                    if tag_part:
                        hidden_tag_classes.add((tag_part.lower(), cls_part))
                    else:
                        hidden_classes.add(cls_part)
                    continue
                m_id = re.fullmatch(r"([A-Za-z][A-Za-z0-9]*)?#([A-Za-z0-9_-]+)", sel)
                if m_id:
                    tag_part, id_part = m_id.group(1), m_id.group(2)
                    if tag_part:
                        hidden_tag_ids.add((tag_part.lower(), id_part))
                    else:
                        hidden_ids.add(id_part)
    return hidden_classes, hidden_ids, hidden_tag_classes, hidden_tag_ids


class _VisibleTextExtractor(HTMLParser):
    """Extract only user-visible text, properly handling HTML5 void elements and hidden CSS/styles."""

    def __init__(self, hidden_classes=(), hidden_ids=(), hidden_tag_classes=(), hidden_tag_ids=()):
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._parts = []
        self._hidden_classes = set(hidden_classes)
        self._hidden_ids = set(hidden_ids)
        self._hidden_tag_classes = set(hidden_tag_classes)
        self._hidden_tag_ids = set(hidden_tag_ids)

    def handle_starttag(self, tag, attrs):
        tag_l = tag.lower()
        if tag_l in _VOID_TAGS:
            return
        if self._skip_depth > 0:
            self._skip_depth += 1
            return
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        style = attr_map.get("style", "")
        classes = set(attr_map.get("class", "").split())
        elem_id = attr_map.get("id", "").strip()
        is_hidden = (
            tag_l in _HIDDEN_TAGS
            or "hidden" in attr_map
            or attr_map.get("aria-hidden", "").strip().lower() == "true"
            or bool(re.search(r"display\s*:\s*none|visibility\s*:\s*hidden", style, re.I))
            or bool(classes & self._hidden_classes)
            or any((tag_l, c) in self._hidden_tag_classes for c in classes)
            or (bool(elem_id) and (elem_id in self._hidden_ids or (tag_l, elem_id) in self._hidden_tag_ids))
        )
        if is_hidden:
            self._skip_depth = 1

    def handle_startendtag(self, tag, attrs):
        return

    def handle_endtag(self, tag):
        if tag.lower() in _VOID_TAGS:
            return
        if self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data):
        if self._skip_depth == 0 and data:
            self._parts.append(data)

    def handle_comment(self, data):
        return

    def text(self):
        return " ".join(" ".join(self._parts).split())


def extract_visible_text(html_body: str) -> str:
    """Return user-visible text from an HTML/plain response body (ignoring comments, scripts, hidden nodes)."""
    if not isinstance(html_body, str) or not html_body.strip():
        return ""
    if "<" not in html_body:
        return " ".join(html_body.split())
    hc, hi, htc, hti = _hidden_css_selectors(html_body)
    parser = _VisibleTextExtractor(hc, hi, htc, hti)
    parser.feed(html_body)
    parser.close()
    return parser.text()


def _sqlite_readonly_uri(path: Path) -> str:
    """Build an RFC-encoded SQLite read-only file URI safe for '#', '?', and spaces."""
    resolved = path.resolve()
    text = str(resolved)
    if text.startswith("\\\\?\\") and re.match(r"[A-Za-z]:[\\/]", text[4:]):
        uri = PureWindowsPath(text[4:]).as_uri()
    else:
        uri = resolved.as_uri()
    return uri + "?mode=ro"


def inspect_sqlite_snapshot(root_dir, *, projected_columns=None):
    """Inspect all SQLite databases under root_dir using streaming per-row hashes (no plaintext rows, no row cap)."""
    root = Path(root_dir)
    databases = {}
    if not root.is_dir():
        return {"databases": databases, "total_tables": 0, "total_rows": 0}
    total_tables = 0
    total_rows = 0
    projected_columns = projected_columns or {}
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink() or path.suffix.lower() not in _SQLITE_SUFFIXES:
            continue
        rel = path.relative_to(root).as_posix()
        conn = None
        try:
            conn = sqlite3.connect(_sqlite_readonly_uri(path), uri=True, timeout=5)
            integrity = conn.execute("PRAGMA integrity_check").fetchone()
            integrity_ok = bool(integrity and str(integrity[0]).lower() == "ok")
            tables = {}
            for (tname,) in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall():
                cols = [row[1] for row in conn.execute(f'PRAGMA table_info("{tname}")').fetchall()]
                count = int(conn.execute(f'SELECT COUNT(*) FROM "{tname}"').fetchone()[0])
                row_hashes, digest = _stream_row_hashes(conn, tname, cols)
                proj_cols = (projected_columns.get(rel) or {}).get(tname)
                proj_hashes = None
                if proj_cols and all(c in cols for c in proj_cols):
                    proj_hashes, _ = _stream_row_hashes(conn, tname, proj_cols)
                tables[tname] = {
                    "columns": cols,
                    "row_count": count,
                    "content_sha256": digest,
                    "row_hashes": row_hashes,
                    "projected_row_hashes": proj_hashes,
                }
                total_tables += 1
                total_rows += count
            databases[rel] = {"integrity_ok": integrity_ok, "tables": tables}
        except sqlite3.Error as exc:
            databases[rel] = {"integrity_ok": False, "error": str(exc), "tables": {}}
        finally:
            if conn is not None:
                conn.close()
    return {"databases": databases, "total_tables": total_tables, "total_rows": total_rows}


def compare_data_snapshots(before, after, *, allow_row_decrease=False, allow_silent_content_mutation=False):
    """Compare V1 vs V2 SQLite snapshots for integrity, schema compatibility, row counts, and content digests."""
    issues = []
    before_dbs = (before or {}).get("databases") or {}
    after_dbs = (after or {}).get("databases") or {}
    for db_name, b_info in before_dbs.items():
        if not b_info.get("integrity_ok"):
            issues.append(f"Pre-upgrade database failed integrity check: {db_name}")
            continue
        if db_name not in after_dbs:
            issues.append(f"Database missing after upgrade: {db_name}")
            continue
        a_info = after_dbs[db_name]
        if not a_info.get("integrity_ok"):
            issues.append(f"SQLite integrity check failed for {db_name}")
            continue
        b_tables = b_info.get("tables") or {}
        a_tables = a_info.get("tables") or {}
        for tname, b_tbl in b_tables.items():
            if tname not in a_tables:
                issues.append(f"Table '{tname}' missing in {db_name} after upgrade")
                continue
            a_tbl = a_tables[tname]
            missing_cols = [c for c in (b_tbl.get("columns") or ()) if c not in (a_tbl.get("columns") or ())]
            if missing_cols:
                issues.append(f"Table '{tname}' in {db_name} lost column(s): {', '.join(missing_cols)}")
            b_rows = int(b_tbl.get("row_count", 0))
            a_rows = int(a_tbl.get("row_count", 0))
            if not allow_row_decrease and a_rows < b_rows:
                issues.append(f"Table '{tname}' in {db_name} lost rows ({b_rows} -> {a_rows})")
            b_cols = list(b_tbl.get("columns") or ())
            a_cols = list(a_tbl.get("columns") or ())
            b_hashes = b_tbl.get("row_hashes")
            a_hashes = a_tbl.get("projected_row_hashes") if b_cols != a_cols else (a_tbl.get("projected_row_hashes") or a_tbl.get("row_hashes"))
            if (not allow_silent_content_mutation and not missing_cols
                    and isinstance(b_hashes, list) and isinstance(a_hashes, list)):
                from collections import Counter
                missing_hist = sum((Counter(b_hashes) - Counter(a_hashes)).values())
                if missing_hist > 0:
                    issues.append(f"Table '{tname}' in {db_name} lost or modified {missing_hist} historical row(s)")
            else:
                b_hash = b_tbl.get("content_sha256")
                a_hash = a_tbl.get("content_sha256")
                if (not allow_silent_content_mutation and b_hash and a_hash
                        and b_rows == a_rows and b_cols == a_cols
                        and b_hash != a_hash):
                    issues.append(f"Table '{tname}' in {db_name} had row content modified silently despite identical row count ({b_rows})")
    for db_name, a_info in after_dbs.items():
        if db_name not in before_dbs and not a_info.get("integrity_ok"):
            issues.append(f"New database failed integrity check: {db_name}")
    return {
        "compatible": not issues,
        "issues": issues,
        "summary": {
            "tables_before": (before or {}).get("total_tables", 0),
            "tables_after": (after or {}).get("total_tables", 0),
            "rows_before": (before or {}).get("total_rows", 0),
            "rows_after": (after or {}).get("total_rows", 0),
        },
    }


def prepare(saved,new_run,new_container,image_id,docker,*,journal=None,resume_record=None):
    previous=(saved.get('metadata',{}).get('group_origin') or {}).get('previous_run_id') or saved.get('metadata',{}).get('conversation_parent')
    if not previous:return None
    from src.application import deployments,runs
    if previous==new_run:raise ValueError('Upgrade lineage cannot refer to itself')
    if runs.get_run_status(previous)['status']!='SUCCEEDED':raise ValueError('Upgrade source must be a verified run')
    state=deployments.status(previous,force=True)
    container=state.get('container')
    if not container:return None
    if docker('inspect','--format','{{index .Config.Labels "agentlab.run"}}',container)!=previous:raise ValueError('Upgrade source container ownership mismatch')
    old_volume=state.get('volume',container+'-data')
    if not old_volume.startswith('agentlab-app-'):raise ValueError('Unexpected upgrade volume')
    mounts=json.loads(docker('inspect','--format','{{json .Mounts}}',container))
    if not any(item.get('Type')=='volume' and item.get('Destination')=='/data' and item.get('Name')==old_volume for item in mounts):
        raise ValueError('Upgrade source data volume does not match its container')
    new_data=(saved.get('metadata',{}).get('deployment') or {}).get('data_directory','/data')
    if state.get('data_directory','/data')!=new_data:
        raise ValueError('Data-directory changes require an explicit migration; previous app kept running')
    record={'previous_run_id':previous,'previous_container':container,'previous_url':state.get('url'),
            'source_volume':old_volume,'target_volume':new_container+'-data','paused':False,'status':'COPYING'}
    try:
        if journal:journal(record)
        if state['status']=='RUNNING':
            paused=docker('inspect','--format','{{.State.Paused}}',container)=='true'
            if paused and not (resume_record and resume_record.get('previous_container')==container and resume_record.get('target_volume')==record['target_volume']):
                raise ValueError('Source app was already paused outside this upgrade; review required')
            if not paused:docker('pause',container)
            record['paused']=True
            if journal:journal(record)
        _,directory=deployments._location(previous,create=False)
        snapshot=directory/state['digest']
        import hashlib
        source_files={str(p.relative_to(snapshot).as_posix()):hashlib.sha256(p.read_bytes()).hexdigest() for p in snapshot.rglob('*') if p.is_file()}
        new_files=saved.get('metadata',{}).get('task',{}).get('output_files',[])
        script=("import shutil,pathlib,hashlib\n"
                "for p in pathlib.Path('/to').iterdir():\n"
                " p.unlink() if p.is_symlink() or p.is_file() else shutil.rmtree(p)\n"
                "shutil.copytree('/from','/to',dirs_exist_ok=True,symlinks=True);\n"
                "root=pathlib.Path('/to').resolve()\n"
                "for cache in root.rglob('__pycache__'):\n"
                " if cache.is_dir() and not cache.is_symlink():shutil.rmtree(cache)\n"
                "for name in "+repr(source_files)+":\n"
                " p=root/'app'/name\n"
                " if not p.resolve().is_relative_to(root):raise ValueError('Copied source path escaped data volume')\n"
                " if p.is_file():\n"
                "  changed=hashlib.sha256(p.read_bytes()).hexdigest()!="+repr(source_files)+"[name]\n"
                "  if changed and p.suffix.lower() not in {'.py','.html','.css','.js'}:\n"
                "   if name in "+repr(new_files)+":raise ValueError('Runtime data conflicts with published source: '+name)\n"
                "  else:p.unlink()\n"
                + _CONTAINER_SNAPSHOT_SNIPPET)
        from uuid import uuid4
        helper='agentlab-upgrade-copy-'+uuid4().hex
        try:
            copy_out = docker('run','--rm','--name',helper,'--label','agentlab.upgrade='+new_run,'--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges',
                   '--memory','256m','--cpus','1','--pids-limit','64','--mount','type=volume,src='+old_volume+',dst=/from,readonly',
                   '--mount','type=volume,src='+record['target_volume']+',dst=/to','--entrypoint','python',image_id,'-c',script)
            captured = None
            if isinstance(copy_out, str):
                for line in copy_out.splitlines():
                    if line.startswith('AGENTLAB_DATA_SNAPSHOT:'):
                        try:
                            captured = json.loads(line.split(':', 1)[1])
                        except ValueError:
                            captured = None
                        break
            if isinstance(captured, dict) and isinstance(captured.get('databases'), dict):
                record['data_snapshot_before'] = captured
                dbs = captured['databases']
                if not dbs:
                    record['data_snapshot_status'] = 'VERIFIED_EMPTY'
                elif all(info.get('integrity_ok') is True for info in dbs.values()):
                    record['data_snapshot_status'] = 'VERIFIED'
                else:
                    record['data_snapshot_status'] = 'CAPTURE_FAILED'
            else:
                record['data_snapshot_status'] = 'CAPTURE_FAILED'
        finally:
            try:docker('rm','-f',helper)
            except (ValueError,OSError):pass
        record['status']='CANDIDATE_TESTING'
        if journal:journal(record)
        return record
    except Exception:
        if record['paused']:docker('unpause',container)
        raise


def verify_candidate_data(record, new_run, image_id, docker):
    """Snapshot V2's data volume after startup and compare against V1's pre-upgrade snapshot.

    Refuses unverified cutover when pre-upgrade snapshot capture failed or is missing.
    """
    if not record:
        return record
    status = record.get("data_snapshot_status")
    before = record.get("data_snapshot_before")
    valid_before = isinstance(before, dict) and isinstance(before.get("databases"), dict)
    if status == "VERIFIED_EMPTY" and valid_before and not before["databases"]:
        return dict(record, data_compatibility={
            "compatible": True,
            "status": "VERIFIED_EMPTY",
            "issues": [],
            "summary": {"tables_before": 0, "tables_after": 0, "rows_before": 0, "rows_after": 0},
        })
    if status == "CAPTURE_FAILED" or not valid_before:
        raise ValueError(
            "Upgrade data migration check failed: pre-upgrade database snapshot is missing, malformed, or capture failed; refusing unverified cutover"
        )
    if status is None and not before["databases"]:
        raise ValueError(
            "Upgrade data migration check failed: pre-upgrade snapshot status is unverified; refusing unverified cutover"
        )
    if not before["databases"]:
        return dict(record, data_compatibility={
            "compatible": True,
            "status": "VERIFIED_EMPTY",
            "issues": [],
            "summary": {"tables_before": 0, "tables_after": 0, "rows_before": 0, "rows_after": 0},
        })
    from uuid import uuid4
    expected_cols = {
        db_name: {tname: list(tbl.get("columns") or ()) for tname, tbl in (info.get("tables") or {}).items()}
        for db_name, info in before["databases"].items()
        if isinstance(info, dict)
    }
    helper = "agentlab-upgrade-verify-" + uuid4().hex
    script = (
        "import pathlib\nroot=pathlib.Path('/to').resolve()\n"
        "EXPECTED_COLS=" + repr(expected_cols) + "\n"
        + _CONTAINER_SNAPSHOT_SNIPPET
    )
    after = None
    try:
        out = docker(
            "run", "--rm", "--name", helper, "--label", "agentlab.upgrade=" + new_run,
            "--network", "none", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--memory", "256m", "--cpus", "1", "--pids-limit", "64",
            "--mount", "type=volume,src=" + record["target_volume"] + ",dst=/to,readonly",
            "--entrypoint", "python", image_id, "-c", script,
        )
        if isinstance(out, str):
            for line in out.splitlines():
                if line.startswith("AGENTLAB_DATA_SNAPSHOT:"):
                    after = json.loads(line.split(":", 1)[1])
                    break
    finally:
        try:
            docker("rm", "-f", helper)
        except (ValueError, OSError):
            pass
    if after is None:
        raise ValueError("Upgrade data migration check failed: could not read post-upgrade SQLite snapshot")
    comparison = compare_data_snapshots(before, after)
    updated = dict(
        record,
        data_snapshot_before=_strip_row_hashes(before),
        data_snapshot_after=_strip_row_hashes(after),
        data_compatibility=comparison,
    )
    if not comparison["compatible"]:
        raise ValueError("Upgrade data migration check failed: " + "; ".join(comparison["issues"]))
    return updated


def finish(record,success,docker):
    if not record:return None
    from src.application import deployments
    import json
    container=record['previous_container']
    if docker('inspect','--format','{{index .Config.Labels "agentlab.run"}}',container)!=record['previous_run_id']:
        raise ValueError('Rollback source ownership mismatch')
    _,directory=deployments._location(record['previous_run_id'],create=False)
    path=directory/'state.json'
    old=json.loads(path.read_text(encoding='utf-8'))
    if success:
        if record['paused'] and docker('inspect','--format','{{.State.Running}}',container)=='true':
            docker('kill',container)
        deployments._save(directory,dict(old,status='STOPPED',url=None,upgrade_successor_volume=record['target_volume']))
        return dict(record,status='ACTIVATED',paused=False)
    if record['paused'] or (old.get('entry_verification') or {}).get('success') is True:
        running=docker('inspect','--format','{{.State.Running}}',container)=='true'
        if not running:docker('start',container)
        elif docker('inspect','--format','{{.State.Paused}}',container)=='true':docker('unpause',container)
        address=docker('port',container,str(old.get('port',8080))+'/tcp').splitlines()[0]
        if not address.startswith('127.0.0.1:'):raise ValueError('Rollback did not expose a local port')
        record=dict(record,previous_url='http://'+address+'/')
        rollback_verification = _verify_restored_app(record['previous_url'], old)
        record['rollback_verification'] = rollback_verification
        deployments._save(directory,dict(old,status='RUNNING',url=record['previous_url']))
    if not record.get('previous_url'):return dict(record,status='PREVIOUS_VERSION_UNAVAILABLE',paused=False)
    return dict(record,status='ROLLED_BACK',paused=False)

def _check_restored_url(origin,path):
    import urllib.request,time
    from src.application.app_controls import _delivery_origin
    if not _delivery_origin(origin):raise ValueError('Invalid rollback origin')
    if not isinstance(path,str) or not path.startswith('/') or path.startswith('//'):raise ValueError('Invalid rollback health path')
    from src.application.deployments import _NoRedirect
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),_NoRedirect())
    for _ in range(20):
        try:
            with opener.open(origin.rstrip('/')+path,timeout=1) as response:
                body = response.read(65536).decode('utf-8', errors='replace')
                if response.status==200 and body.strip() and not any(m in body for m in _TRACEBACK_MARKERS):
                    return body
        except OSError:pass
        time.sleep(.25)
    raise ValueError(f'Previous version did not pass restored business check on {path}')


def _expected_visible_texts(value):
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, (list, tuple)):
        return [item.strip() for item in value if isinstance(item, str) and item.strip()]
    return []


def _verify_restored_app(origin, old_state):
    """Verify both health_path and all declared feature entries (including root) after rollback."""
    health_path = (old_state or {}).get('health_path', '/')
    health_body = _check_restored_url(origin, health_path)
    bodies = {health_path: health_body}
    checked = [{'path': health_path, 'name': 'health', 'status': 'PASSED'}]
    failed = []
    for entry in (old_state or {}).get('feature_entries') or ():
        if not isinstance(entry, dict):
            continue
        epath = entry.get('path')
        if not isinstance(epath, str) or not epath.startswith('/'):
            continue
        try:
            body = bodies[epath] if epath in bodies else _check_restored_url(origin, epath)
            bodies[epath] = body
            visible_body = extract_visible_text(body)
            for expected_text in _expected_visible_texts(entry.get('visible_text')):
                if expected_text not in visible_body:
                    raise ValueError(f"Expected visible text '{expected_text}' missing on restored route {epath}")
            checked.append({'path': epath, 'name': entry.get('name', epath), 'status': 'PASSED'})
        except ValueError as exc:
            failed.append({'path': epath, 'error': str(exc)})
    if failed:
        raise ValueError('Restored previous version failed feature regression: ' + '; '.join(f['error'] for f in failed))
    return {'passed': True, 'health_path': health_path, 'checked_entries': checked, 'failed_entries': failed}

def recover_failed_upgrade(run_id):
    """Retry operational rollback; never rewrite a Graph verdict or source artifact."""
    from src.application import deployments
    state=deployments.status(run_id,force=True)
    if state.get('status')!='FAILED' or not state.get('upgrade'):raise ValueError('No failed upgrade to recover')
    recovered=finish(state['upgrade'],False,deployments._docker)
    _,directory=deployments._location(run_id,create=False)
    return deployments._save(directory,dict(state,upgrade=recovered))
