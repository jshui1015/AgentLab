"""Compact, responsive run overview; official metrics are used unchanged."""
from html import escape
from urllib.parse import urlsplit
from src.observability.redaction import redact

_STYLE = """
<style>
.trace-run-summary{border:1px solid var(--border-color-primary,#e2e8f0);border-radius:14px;
padding:16px;background:var(--block-background-fill,#fff);color:var(--body-text-color,#1e293b)}
.trace-run-header{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px}
.trace-run-heading{font-size:14px;font-weight:600}
.trace-run-badge{display:inline-flex;align-items:center;gap:6px;padding:4px 9px;border-radius:20px;
font-size:12px;font-weight:600;background:var(--run-tint,#f1f5f9);color:var(--run-color,#475569)}
.trace-run-dot{width:6px;height:6px;border-radius:50%;background:currentColor}
.trace-run-caption{font-size:12px;color:var(--body-text-color-subdued,#64748b);margin:6px 0 12px}
.trace-run-metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(125px,1fr));gap:8px}
.trace-run-metric{padding:10px 12px;border:1px solid var(--border-color-primary,#e2e8f0);border-radius:10px;
background:var(--background-fill-secondary,#f8fafc);min-width:0}
.trace-run-label{display:block;font-size:11px;color:var(--body-text-color-subdued,#64748b);margin-bottom:5px}
.trace-run-value{display:block;font-size:18px;font-weight:600;line-height:1.25;font-variant-numeric:tabular-nums}
.trace-run-summary details{margin-top:12px;font-size:12px;color:var(--body-text-color-subdued,#64748b)}
.trace-run-summary details summary{cursor:pointer}
.trace-run-info{display:grid;gap:6px;padding-top:8px;overflow-wrap:anywhere}
.trace-run-info code{font-size:11px;user-select:all}
</style>
"""
_STATES={
 "SUCCEEDED":("Completed","#15803d","#dcfce7"),
 "FAILED":("Failed","#b91c1c","#fee2e2"),
 "RUNNING":("Running","#4338ca","#e0e7ff"),
 "WAITING_APPROVAL":("Awaiting approval","#92400e","#fef3c7"),
 "WAITING_HUMAN":("Awaiting your answer","#92400e","#fef3c7"),
 "CANCELLED":("Cancelled","#475569","#f1f5f9"),
 "UNKNOWN":("Needs review","#92400e","#fef3c7"),
}

def _text(value):
    return escape(redact(value),quote=True)

def _duration(value):
    if not isinstance(value,(int,float)) or value<0:
        return "N/A"
    if value<60:
        return f"{value:.1f} s"
    # Keep decimal seconds so boundary values never render as "1m 60s".
    return f"{int(value//60)}m {value%60:04.1f}s" if value%60<59.95 else f"{int(value//60)+1}m 00.0s"

def render_run_summary(data):
    metrics=data.get("metrics",{})
    status=metrics.get("status","UNKNOWN")
    label,color,tint=_STATES.get(status,(str(status).replace("_"," ").title(),"#475569","#f1f5f9"))
    total=metrics.get("node_count");done=metrics.get("succeeded_node_count")
    caption=(f"{done} of {total} nodes completed" if isinstance(total,int) and total>0 and isinstance(done,int)
             else "Execution overview")
    nodes=f"{done} / {total}" if isinstance(total,int) and isinstance(done,int) and total>0 else "N/A"
    def count(value):
        return str(value) if isinstance(value,int) and value>=0 else "N/A"
    items=[("Total time",_duration(metrics.get("total_elapsed_seconds"))),
           ("Active execution",_duration(metrics.get("active_elapsed_seconds"))),
           ("Human wait",_duration(metrics.get("human_wait_elapsed_seconds"))),
           ("Request wait (sum)",_duration(metrics.get("human_request_seconds_sum"))),
           ("Model requests",count(data.get("model_calls"))),
           ("Completed nodes",nodes),("Rework rounds",count(metrics.get("revision_count")))]
    validation=data.get("validation_summary",{})
    items.extend([("Delivery",validation.get("delivery_status","UNKNOWN").replace("_"," ").title()),
                  ("Workflow status",label),("Artifact validation",validation.get("artifact_validation","UNVERIFIED").replace("_"," ").title())])
    delivery = validation.get("delivery_status")
    if status == "SUCCEEDED" and delivery == "FAILED":
        label, color, tint = "Verification failed", "#991b1b", "#fee2e2"
    elif status == "SUCCEEDED" and delivery in {"PARTIALLY_VERIFIED", "EXECUTION_SUCCEEDED"}:
        label, color, tint = "Needs review", "#92400e", "#fef3c7"
    timing=data.get("timing_breakdown")
    if timing:
        items.extend([("Observed model time",_duration(timing.get("model_wall_seconds"))),
                      ("Observed tool time",_duration(timing.get("tool_wall_seconds"))),
                      ("Other active (estimate)",_duration(timing.get("other_active_seconds_estimate")))])
    cells="".join(f'<div class="trace-run-metric"><span class="trace-run-label">{_text(k)}</span>'
                  f'<span class="trace-run-value">{_text(v)}</span></div>' for k,v in items)
    export=(f'{data.get("pending_exports",0)} records pending export'
            if data.get("exporter")=="langfuse" else "Stored locally · external export disabled")
    info=f'<span>Trace ID: <code>{_text(data.get("trace_id","N/A"))}</code></span><span>{_text(export)}</span>'
    url=data.get("external_url")
    try:
        parsed=urlsplit(url) if isinstance(url,str) else None
        if parsed and parsed.scheme in {"http","https"} and parsed.hostname and not parsed.username and not parsed.password:
            info+=f'<a href="{_text(url)}" target="_blank" rel="noopener noreferrer">Open Langfuse trace ↗</a>'
    except ValueError:
        pass
    return (_STYLE+'<section class="trace-run-summary" aria-label="Run summary">'
            '<div class="trace-run-header"><span class="trace-run-heading">Run summary</span>'
            f'<span class="trace-run-badge" style="--run-color:{color};--run-tint:{tint}">'
            f'<span class="trace-run-dot" aria-hidden="true"></span>{_text(label)}</span></div>'
            f'<p class="trace-run-caption">{_text(caption)}</p><div class="trace-run-metrics">{cells}</div>'
            '<details><summary>Trace information</summary><div class="trace-run-info">'+info+'</div></details></section>')
