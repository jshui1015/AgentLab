"""Observed span timing; overlapping/parallel calls are not added as wall time."""
def interval_seconds(intervals):
    merged=[]
    for a,b in sorted(intervals):
        if merged and a<=merged[-1][1]:merged[-1]=(merged[-1][0],max(b,merged[-1][1]))
        else:merged.append((a,b))
    return sum(b-a for a,b in merged)


def breakdown(observations,metrics):
    groups={'generation':[],'tool':[]}
    unknown=0
    for row in observations:
        if row.get('kind') not in groups:continue
        a,b=row.get('started_at'),row.get('ended_at')
        if not isinstance(a,(int,float)) or not isinstance(b,(int,float)) or b<a or row.get('data',{}).get('duration_unknown'):
            unknown+=1;continue
        groups[row['kind']].append((a,b))
    model,tool=groups['generation'],groups['tool']
    model_wall,tool_wall=interval_seconds(model),interval_seconds(tool)
    combined=interval_seconds(model+tool)
    active=metrics.get('active_elapsed_seconds')
    return {'model_call_seconds_sum':sum(b-a for a,b in model),'tool_call_seconds_sum':sum(b-a for a,b in tool),
        'model_wall_seconds':model_wall,'tool_wall_seconds':tool_wall,'model_tool_overlap_seconds':model_wall+tool_wall-combined,
        'other_active_seconds_estimate':max(0,active-combined) if isinstance(active,(int,float)) else None,
        'human_wait_seconds':metrics.get('human_wait_elapsed_seconds'),'total_seconds':metrics.get('total_elapsed_seconds'),
        'unknown_duration_calls':unknown,'scope':'Observed spans; parallel/nested durations overlap. Other active time is an estimate, not a measured CPU duration.'}
