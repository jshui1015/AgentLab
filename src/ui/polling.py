"""Polling cadence for active work, live services and immutable terminal runs."""
def deployment_interval(task_status, deployment_status):
    if task_status not in {'SUCCEEDED','FAILED','CANCELLED'}:return 5.0
    if deployment_status in {'STARTING','NOT_DEPLOYED'} and task_status=='SUCCEEDED':return 2.0
    if deployment_status in {'RUNNING','UNAVAILABLE'}:return 30.0
    return None


def ui_state_token(conversation_key, state_version=0, run_id=""):
    return (str(conversation_key or ""), int(state_version or 0), str(run_id or ""))


def is_stale_callback(callback_token, current_token):
    """True when an async UI callback belongs to an older conversation, run, or state version."""
    cb_conv, cb_ver, cb_run = ui_state_token(*callback_token)
    cur_conv, cur_ver, cur_run = ui_state_token(*current_token)
    if cb_conv and cur_conv and cb_conv != cur_conv:
        return True
    if cb_ver < cur_ver:
        return True
    if cb_run and cur_run and cb_run != cur_run:
        return True
    return False
