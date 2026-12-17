"""Resolve a stable delivery to its currently usable version without Docker calls."""
def context(run_id, *, inspect_container=False):
    from src.application import runs,deployments
    from src.application.app_controls import access_status
    from src.application.conversation_service import store
    if not (runs.PROJECT_ROOT/'runs'/'conversation-state.sqlite').exists():return None
    db=store();version=db.delivery_version(run_id)
    if not version:
        try:
            parent=runs.read_run_checkpoint(run_id)['metadata'].get('conversation_parent')
            version=db.delivery_version(parent) if parent else None
        except (OSError,ValueError,KeyError):return None
    if not version:return None
    with db.connection() as connection:
        rows=[dict(r) for r in connection.execute('SELECT * FROM delivery_versions WHERE delivery_id=? ORDER BY rowid',(version['delivery_id'],))]
    candidates=[version['current_run_id'],*[r['run_id'] for r in reversed(rows) if r['run_id']!=version['current_run_id']]]
    available=None;canonical=None
    for identity in candidates:
        try:
            state=deployments.status(identity,inspect_container=inspect_container)
            if state.get("status") != "RUNNING":
                continue
            expected = runs.read_run_checkpoint(identity)["metadata"]["task"].get("feature_entries")
            if access_status(state, expected):
                available=state;available['run_id']=identity;break
        except (OSError,ValueError,KeyError):continue
    # The first observed version's browser heading gives a stable app name.
    for row in rows:
        try:
            initial=deployments.status(row['run_id'],inspect_container=False)
            features=(initial.get('entry_verification') or {}).get('features',[])
            if features and features[0].get('visible_heading'):
                canonical=features[0]['visible_heading'];break
        except (OSError,ValueError,KeyError):continue
    versions=[]
    for row in rows:
        try:deployment=deployments.status(row['run_id'],inspect_container=False)
        except (OSError,ValueError,KeyError):deployment={'status':'UNKNOWN'}
        versions.append({'run_id':row['run_id'],'deployment_status':deployment.get('status'),'url':deployment.get('url')})
    document=False
    if not available:
        try:
            checkpoint=runs.read_run_checkpoint(version['current_run_id'])
            outputs=checkpoint['metadata']['task'].get('output_files',[])
            document=bool(outputs) and all(not str(n).endswith(('.html','.py','.js')) for n in outputs)
        except (OSError,ValueError,KeyError):pass
    return {**version,'selected_run_id':run_id,'source_run_id':version['current_run_id'],
        'available_run_id':available.get('run_id') if available else version['current_run_id'] if document else None,
        'first_run_id':rows[0]['run_id'] if rows else run_id,'versions':versions,
        'kind':'document' if document else 'application','available':available,'display_name':canonical or version['name']}

def card(run_id,language='en',fallback_state=None,inspect_container=True):
    from src.application import deployments
    from src.application.app_controls import delivery_text
    from html import escape
    resolved=context(run_id,inspect_container=inspect_container)
    state=resolved.get('available') if resolved else None
    if state:
        state=dict(state)
        entries=state.get('feature_entries') or []
        if len(entries)==1:state['feature_entries']=[{**entries[0],'name':resolved['display_name']}]
        note=delivery_text(state,chinese=language=='zh')
        if resolved['source_run_id']!=resolved['available_run_id']:
            note=('新版源码已完成，但尚未成为可用实例。以下是仍可用的版本。' if language=='zh' else 'The newer source version is not the usable instance yet. The available version is linked below.')+'\n\n'+note
        return note
    if resolved and resolved['kind']=='document':
        from src.application import runs
        from src.evaluation.validation_summary import verified
        if not verified(runs.get_run_status(resolved['source_run_id'])):
            return ('文档未通过完整验收，请在工作区复核。' if language=='zh' else 'Document verification is incomplete. Review the workspace.')
        return ('当前文档版本已完成，可在工作区预览和下载。' if language=='zh' else 'The current document version is complete. Preview and download it in the workspace.')
    requested=fallback_state if fallback_state is not None else deployments.status(run_id,inspect_container=False)
    return delivery_text(requested,chinese=language=='zh')


def version_choices(run_id):
    """Return (dropdown_choices, selected_run_id) for all versions under a stable delivery_id."""
    if not run_id:
        return [], ""
    resolved = context(run_id, inspect_container=False)
    if not resolved or len(resolved.get('versions') or ()) < 2:
        return [], run_id
    choices = []
    for idx, item in enumerate(resolved['versions'], 1):
        status = item.get('deployment_status') or 'UNKNOWN'
        tag = f"v{idx} · {item['run_id'][:8]} ({status})"
        if item['run_id'] == resolved.get('source_run_id'):
            tag += " · latest"
        choices.append((tag, item['run_id']))
    valid_ids = {rid for _, rid in choices}
    selected = run_id if run_id in valid_ids else resolved.get('source_run_id') or choices[-1][1]
    return choices, selected


def _version_pair(run_id):
    resolved = context(run_id, inspect_container=False)
    versions = [item['run_id'] for item in (resolved or {}).get('versions') or ()]
    if len(versions) < 2:
        return None, None, resolved
    if run_id in versions and versions.index(run_id) > 0:
        idx = versions.index(run_id)
        return versions[idx - 1], versions[idx], resolved
    return versions[-2], versions[-1], resolved


def diff_versions(run_id, *, chinese=False):
    """Compare deliverables between the current version and its immediate predecessor."""
    import difflib
    from src.application import runs
    prev_id, curr_id, resolved = _version_pair(run_id)
    if not prev_id or not curr_id:
        return "当前交付物只有一个版本，暂无历史版本可对比。" if chinese else "This delivery only has one version; there is no earlier version to compare."
    def _files(rid):
        ws = runs.get_run_workspace(rid)
        cp = runs.read_run_checkpoint(rid)
        outputs = (cp.get('metadata') or {}).get('task', {}).get('output_files') or ()
        out = {}
        for rel in outputs:
            p = ws / rel
            if p.is_file():
                try:
                    out[rel] = p.read_text(encoding='utf-8', errors='replace').splitlines()
                except OSError:
                    pass
        return out
    old_files = _files(prev_id)
    new_files = _files(curr_id)
    all_names = sorted(set(old_files) | set(new_files))
    added, removed, changed, unchanged = [], [], [], 0
    for name in all_names:
        if name not in old_files:
            added.append(f"`{name}` (+{len(new_files[name])})")
        elif name not in new_files:
            removed.append(f"`{name}` (-{len(old_files[name])})")
        elif old_files[name] != new_files[name]:
            diff = list(difflib.unified_diff(old_files[name], new_files[name], lineterm=''))
            plus = sum(1 for l in diff if l.startswith('+') and not l.startswith('+++'))
            minus = sum(1 for l in diff if l.startswith('-') and not l.startswith('---'))
            changed.append(f"`{name}` (+{plus}/-{minus})")
        else:
            unchanged += 1
    header = (f"**版本对比**：`{prev_id[:8]}` → `{curr_id[:8]}`" if chinese
              else f"**Version diff**: `{prev_id[:8]}` → `{curr_id[:8]}`")
    lines = [header]
    if added:
        lines.append(("新增文件：" if chinese else "Added: ") + ", ".join(added))
    if changed:
        lines.append(("修改文件：" if chinese else "Modified: ") + ", ".join(changed))
    if removed:
        lines.append(("移除文件：" if chinese else "Removed: ") + ", ".join(removed))
    if not (added or changed or removed):
        lines.append("两版交付文件内容一致。" if chinese else "No file differences between these two versions.")
    elif unchanged:
        lines.append(f"未变更文件：{unchanged} 个" if chinese else f"Unchanged files: {unchanged}")
    return "\n\n".join(lines)


def rollback_version(run_id, *, chinese=False):
    """Stop the current deployment (if running) and start the previous verified version."""
    from src.application import deployments
    from src.application.app_controls import delivery_text
    prev_id, curr_id, resolved = _version_pair(run_id)
    if not prev_id or not curr_id:
        return "当前交付物没有可回滚的历史版本。" if chinese else "There is no earlier version to roll back to."
    try:
        curr_state = deployments.status(curr_id, inspect_container=False)
        if curr_state.get('status') == 'RUNNING':
            deployments.stop(curr_id)
    except (OSError, ValueError):
        pass
    restored = deployments.start(prev_id)
    prefix = (f"已切换回上一版本（`{prev_id[:8]}`）：" if chinese
              else f"Rolled back to previous version (`{prev_id[:8]}`):")
    detail = delivery_text(restored, chinese=chinese) or (
        f"当前状态：{restored.get('status')}" if chinese else f"Status: {restored.get('status')}")
    return prefix + "\n\n" + detail
