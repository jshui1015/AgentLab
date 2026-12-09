"""Resolve a stable delivery to its currently usable version without Docker calls."""
def context(run_id, *, inspect_container=False):
    from src.application import runs,deployments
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
            if state.get('status')=='RUNNING' and (state.get('entry_verification') or {}).get('success') is True:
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
        return ('当前文档版本已完成，可在工作区预览和下载。' if language=='zh' else 'The current document version is complete. Preview and download it in the workspace.')
    requested=fallback_state if fallback_state is not None else deployments.status(run_id,inspect_container=False)
    return delivery_text(requested,chinese=language=='zh')
