"""Render runtime facts without turning model prose into a success verdict."""
def progress(snapshot, language='en'):
    from html import escape
    zh=language=='zh'
    status=snapshot.get('status','UNKNOWN')
    nodes=snapshot.get('subtasks',[])
    done=sum(n.get('status')=='SUCCEEDED' for n in nodes)
    descriptions={
      'RUNNING':('Work is in progress.','任务正在进行中。'),
      'SUCCEEDED':('Execution has finished. See the delivery message for verified results.','执行已结束，请查看交付消息中的验收成果。'),
      'FAILED':('Execution stopped before verification could complete. The saved requirements remain available for recovery.','执行未能完成验收，已保存的需求仍可用于恢复。'),
      'WAITING_APPROVAL':('I am waiting for your approval before continuing.','正在等待你的审批，回复后才能继续。'),
      'WAITING_HUMAN':('I am waiting for your response before continuing.','正在等待你的回复，回复后才能继续。')}
    pair=descriptions.get(status,('The task is being prepared.','任务正在准备中。'))
    text=pair[1 if zh else 0]
    if nodes:text+=f' 已完成 {done}/{len(nodes)} 个步骤。' if zh else f' {done} of {len(nodes)} steps are complete.'
    active=[str(n.get('id','')) for n in nodes if n.get('status')=='RUNNING']
    details='Task status: '+status+('\nCurrently running: '+', '.join(active) if active else '')
    return text+'\n\n<details><summary>'+('执行详情' if zh else 'Execution details')+'</summary><pre>'+escape(details)+'</pre></details>'

def queued(kind, language='en'):
    if language=='zh':
        if kind=='pause':return '已收到暂停请求。当前动作结束后，任务会在安全边界暂停。'
        return '已保存你的变更。当前版本通过验收后，会在新版本中应用；如果当前任务失败，变更会保留用于恢复。'
    if kind=='pause':return 'Pause requested. The current action may still be running; execution will pause at a safe boundary.'
    return 'Your changes have been saved. Once the current version passes verification, I will apply them in a new version. If this run fails, the changes will remain saved for recovery.'


def _language(task, language=None):
    import re
    selected=language or task.get('output_language') or task.get('language')
    if selected in {'en','zh'}:return selected
    goal=task.get('original_user_request') or task.get('goal') or ''
    return 'zh' if re.search(r'[\u3400-\u9fff]',goal) else 'en'


def task_result(result, outputs=(), *, task=None, continuation=False, language=None):
    """Present trusted state in one language; raw diagnostics stay in details."""
    from html import escape
    from src.application.app_controls import delivery_text
    task=task or {}
    zh=_language(task,language)=='zh'
    def say(en,cn):return cn if zh else en
    status=result.get('status','UNKNOWN')
    deployment=result.get('deployment') or {}
    entries=deployment.get('feature_entries') or task.get('feature_entries') or []
    web=bool(entries or deployment.get('kind') in {'flask','static','python_http'})
    verification=deployment.get('entry_verification') or {}
    passed=[f.get('path') for f in verification.get('features',[]) if f.get('passed') is True]
    expected=[e.get('path') for e in entries]
    ready=(deployment.get('status')=='RUNNING' and verification.get('success') is True
           and (not entries or passed==expected))
    if status=='SUCCEEDED' and (not web or ready):
        title=say('The updated delivery is ready.' if continuation else 'Your delivery is ready.',
                  '更新后的成果已可使用。' if continuation else '成果已可使用。')
    elif status=='SUCCEEDED' and web:
        title=say('Implementation passed verification; application delivery is not ready yet.',
                  '实现已通过验收，但应用尚未完成交付。')
    elif status in {'WAITING_APPROVAL','WAITING_HUMAN'}:
        title=say('I need your response before I can continue. Please review the pending request.',
                  '需要你的回复才能继续，请查看待处理的请求。')
    else:
        title=say('This update has not passed verification.' if continuation else 'This task has not passed verification.',
                  '本次更新尚未通过验收。' if continuation else '本次任务尚未通过验收。')
    lines=[title]
    if status=='SUCCEEDED' and web:
        if ready:
            lines.append(delivery_text(deployment,chinese=zh))
        elif verification and verification.get('success') is not True or deployment.get('status')=='RUNNING':
            lines.append(say('The application has not passed its access checks. A verified link is not available yet.',
                             '应用入口尚未通过访问检查，目前没有经过验证的链接。'))
        elif deployment.get('status') in {'FAILED','UNAVAILABLE'}:
            lines.append(say('The application could not be started. A verified link is not available yet.',
                             '应用启动失败，目前没有经过验证的链接。'))
        elif deployment.get('status')=='STARTING':
            lines.append(say('The application is starting. Its link will be available after access checks pass.',
                             '应用正在启动，访问检查通过后才会提供链接。'))
        elif deployment.get('status')=='STOPPED':
            lines.append(say('The application is stopped. Ask here to start it again.',
                             '应用已停止，可以在这里要求重新启动。'))
        else:
            lines.append(say('Deployment has not completed. A verified link is not available yet.',
                             '部署尚未完成，目前没有经过验证的链接。'))
    elif status=='SUCCEEDED':
        lines.append(say('Available in the workspace: ','可在工作区查看：')+
            ', '.join('['+str(n).replace('[','').replace(']','')+'](#artifact-'+__import__('urllib.parse',fromlist=['quote']).quote(__import__('json').dumps([result.get('run_id',''),str(n)],ensure_ascii=False),safe='')+')' for n in result.get('output_files',outputs))+say('.','。'))
    errors=[str(result['error'])] if result.get('error') else []
    failures=[n for n in result.get('results',{}).values() if n.get('success') is False]
    for key,node in result.get('results',{}).items():
        if node.get('success') is False:
            reason=node.get('error') or node.get('feedback')
            if reason:errors.append(str(key)+': '+str(reason))
    # Classification uses runtime fields only. Never translate an arbitrary QA
    # claim into a new assertion about implementation or deployment.
    if status not in {'SUCCEEDED','WAITING_APPROVAL','WAITING_HUMAN'}:
        if any(n.get('failure_kind')=='environment_error' for n in failures):
            lines.append(say('The verification environment encountered a problem; the result remains unverified.',
                             '验收环境出现问题，成果尚未完成验证。'))
        elif any((n.get('browser_acceptance') or {}).get('success') is False for n in failures):
            lines.append(say('The page has not passed browser checks. This version is not ready to use.',
                             '页面尚未通过浏览器检查，本版本暂未完成交付。'))
        else:
            lines.append(say('Verification did not finish successfully. The result cannot yet be treated as complete.',
                             '验收尚未成功完成，目前不能将成果视为已完成。'))
    details='Run ID: '+str(result.get('run_id',''))+'\nTask status: '+status
    if errors:details+='\n'+'\n'.join(errors)
    if deployment:
        details+='\nDeployment status: '+str(deployment.get('status','UNKNOWN'))
        if deployment.get('error'):details+='\n'+str(deployment['error'])
    label=say('Execution details','执行详情')
    lines.append('<details><summary>'+label+'</summary><pre>'+escape(details)+'</pre></details>')
    return '\n\n'.join(lines)
