"""Polling cadence for active work, live services and immutable terminal runs."""
def deployment_interval(task_status, deployment_status):
    if task_status not in {'SUCCEEDED','FAILED','CANCELLED'}:return 5.0
    if deployment_status in {'STARTING','NOT_DEPLOYED'} and task_status=='SUCCEEDED':return 2.0
    if deployment_status in {'RUNNING','UNAVAILABLE'}:return 30.0
    return None
