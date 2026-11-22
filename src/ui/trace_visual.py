"""Dependency graph and grouped call cards, without scripts or external assets."""
import hashlib
import json
from html import escape
from datetime import datetime
from src.observability.redaction import redact
from src.ui.trace_presentation import node_key, retry_recovered

_STYLE = """
<style>
.trace-viz{color:var(--body-text-color,#222);font-size:13px}
.trace-viz-scroll{overflow:auto;max-height:460px;border:1px solid var(--border-color-primary,#ddd);border-radius:12px;padding:8px;margin:10px 0 16px}
.trace-viz svg{display:block}
.trace-viz .dag-node rect{fill:var(--block-background-fill,#fff);stroke:var(--border-color-primary,#ccc);stroke-width:1.5}
.trace-viz a.dag-node,.trace-viz a.dag-node:visited,.trace-viz a.dag-node:hover,.trace-viz a.dag-node text{ text-decoration:none !important;cursor:pointer }
.trace-viz .dag-node:focus rect{stroke:#6366f1;stroke-width:2.5}
.trace-viz .dag-node:hover rect{stroke:#6366f1;stroke-width:2.5}
.trace-viz .dag-node text{fill:var(--body-text-color,#222);font-family:inherit}
.trace-viz .dag-node .dag-state{font-size:11px;fill:var(--node-color,#64748b)}
.trace-viz .dag-node .dag-meta{font-size:11px;fill:var(--body-text-color-subdued,#666)}
.trace-viz .dag-edge{stroke:var(--border-color-primary,#a1a1aa);stroke-width:1.5;fill:none}
.trace-viz-note{font-size:12px;color:var(--body-text-color-subdued,#666);margin:6px 0}
.trace-call-groups{display:grid;gap:12px}
.trace-call-group{border:1px solid var(--border-color-primary,#ddd);border-radius:12px;padding:12px;scroll-margin-top:80px}
.trace-call-group:target{outline:2px solid #6366f1;outline-offset:2px}
.trace-call-heading{display:flex;flex-wrap:wrap;align-items:center;gap:6px 12px;margin-bottom:8px}
.trace-call-heading strong{font-size:14px}
.trace-call-heading span{font-size:12px;opacity:.8}
.trace-call{border-top:1px solid var(--border-color-primary,#ddd);padding:8px 0}
.trace-call summary{cursor:pointer;display:flex;align-items:center;flex-wrap:wrap;gap:6px 10px;list-style:revert}
.trace-call summary .call-operation{flex:1;min-width:120px;overflow-wrap:anywhere}
.trace-call-tag{font-size:11px;padding:2px 7px;border-radius:6px;background:var(--background-fill-secondary,#f3f4f6)}
.trace-call-state{font-size:11px;color:var(--call-color,#64748b)}
.trace-call-meta{font-size:11px;opacity:.8;margin-top:7px}
.trace-call pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:240px;overflow:auto;font-size:12px}
.trace-call-error{border-left:3px solid #dc2626;padding-left:8px;white-space:pre-wrap;overflow-wrap:anywhere}
.trace-call-groups .trace-call-list{max-height:440px;overflow:auto}
</style>
"""
_COLORS={"SUCCEEDED":"#15803d","FAILED":"#dc2626","RUNNING":"#4f46e5",
         "WAITING_APPROVAL":"#b45309","WAITING_HUMAN":"#b45309","INTERRUPTED":"#b45309","UNKNOWN":"#b45309"}

def _id(name):
    return "trace-node-" + hashlib.sha256(str(name).encode()).hexdigest()[:16]

def _esc(value):
    return escape(redact(value),quote=True)

def _duration(obs):
    if obs.get("ended_at") is None or obs.get("data",{}).get("duration_unknown"):
        return None
    return max(0,obs["ended_at"]-obs["started_at"])

def _seconds(value):
    return "N/A" if value is None else f"{value:.2f} s"

def _nodes(data):
    dependencies={k:list(v) for k,v in data.get("dependencies",{}).items()}
    for node in data.get("node_states",{}):
        dependencies.setdefault(node,[])
    # Retain nodes missing from the latest plan, such as interrupted/delegated observations.
    for obs in data.get("observations",[]):
        node = node_key(data,obs.get("data",{}).get("subtask_id"))
        if node:
            dependencies.setdefault(node,[])
    for inputs in list(dependencies.values()):
        for parent in inputs:
            dependencies.setdefault(parent,[])
    return dependencies

def _layout(dependencies):
    remaining=dict(dependencies);depths={};cyclic=False
    while remaining:
        ready=[n for n,parents in remaining.items() if all(p in depths for p in parents)]
        if not ready:
            # Do not invent a successful topological order for malformed/partial historical plans.
            cyclic=True
            base=max(depths.values(),default=-1)+1
            for node in remaining:depths[node]=base
            break
        for node in ready:
            depths[node]=max((depths[p]+1 for p in remaining[node]),default=0)
            del remaining[node]
    return depths,cyclic

def _node_info(data,node):
    state=data.get("node_states",{}).get(node,{})
    spans=[o for o in data.get("observations",[]) if o.get("kind")=="agent"
           and o.get("data",{}).get("subtask_id")==node]
    seconds=[_duration(o) for o in spans]
    duration=sum(s for s in seconds if s is not None) if seconds and all(s is not None for s in seconds) else None
    actor=state.get("actor_id") or next((o["data"].get("actor_id") for o in reversed(spans) if o["data"].get("actor_id")),"Unknown")
    attempt=state.get("attempt")
    return state.get("status","UNKNOWN"),actor,attempt,duration

def render_dependency_graph(data,dependencies):
    if not dependencies:
        return '<p class="trace-viz-note">No task graph recorded yet.</p>'
    depths,cyclic=_layout(dependencies);positions={};counts={}
    for node,depth in depths.items():
        row=counts.get(depth,0);counts[depth]=row+1;positions[node]=(16+depth*270,18+row*112)
    width=max(560, max(x for x,y in positions.values())+260)
    height=max(y for x,y in positions.values())+108
    # Stable marker IDs are scoped to this run, not user-controlled names.
    marker="trace-arrow-"+hashlib.sha256(str(data.get("run_id","")).encode()).hexdigest()[:10]
    svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" role="img" aria-label="Task dependency graph">',
         f'<defs><marker id="{marker}" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">'
         '<path d="M0,0 L8,4 L0,8 Z" fill="#a1a1aa"/></marker></defs>']
    for node,parents in dependencies.items():
        x,y=positions[node]
        for parent in parents:
            px,py=positions[parent];start=px+238;mid=(start+x)/2
            svg.append(f'<path class="dag-edge" d="M {start} {py+45} C {mid} {py+45}, {mid} {y+45}, {x} {y+45}" marker-end="url(#{marker})"><title>{_esc(parent)} → {_esc(node)}</title></path>')
    for node,(x,y) in positions.items():
        status,actor,attempt,duration=_node_info(data,node);color=_COLORS.get(status,"#64748b")
        label=str(node);short=label[:27]+("…" if len(label)>27 else "")
        agent=str(actor)[:24];attempt="N/A" if attempt is None else attempt
        svg.append(f'<a href="#{_id(node)}" class="dag-node" style="--node-color:{color};text-decoration:none" aria-label="{_esc(node)} calls">'
                   f'<title>{_esc(node)} · {_esc(actor)} · {_esc(status)}. Select to view calls.</title>'
                   f'<rect x="{x}" y="{y}" width="238" height="90" rx="10"/>'
                   f'<rect x="{x}" y="{y+14}" width="4" height="62" style="fill:{color};stroke:none"/>'
                   f'<text x="{x+14}" y="{y+24}" font-size="13" font-weight="600">{_esc(short)}</text>'
                   f'<text class="dag-state" x="{x+14}" y="{y+44}">{_esc(status.replace("_"," ").title())}</text>'
                   f'<text class="dag-meta" x="{x+14}" y="{y+62}">{_esc(agent)} · Attempts {_esc(attempt)}</text>'
                   f'<text class="dag-meta" x="{x+14}" y="{y+79}">Observed execution {_seconds(duration)}</text></a>')
    svg.append("</svg>")
    warning='<p class="trace-viz-note">Some dependencies are cyclic; the graph is not a valid execution order.</p>' if cyclic else ""
    return ('<h4>Task dependencies</h4><p class="trace-viz-note">Arrows show prerequisites. Select a node to jump to its calls. Scroll horizontally for larger graphs.</p>'
            +warning+'<div class="trace-viz-scroll">'+"".join(svg)+"</div>")

def render_calls(data,dependencies):
    groups={node:[] for node in dependencies}
    groups[None]=[]
    kinds={"generation","tool","protocol","protocol_error","verification","negotiation"}
    for obs in data.get("observations",[]):
        if obs.get("kind") in kinds:
            groups.setdefault(node_key(data,obs.get("data",{}).get("subtask_id")),[]).append(obs)
    html=['<h4>Calls by task node</h4><p class="trace-viz-note">Each row is a recorded operation, not necessarily a new external execution. Expand a row for arguments, results or errors. Inputs and outputs follow the configured capture policy.</p>',
          '<div class="trace-call-groups">']
    order=([None] if groups.get(None) else [])+[n for n in groups if n is not None]
    for node in order:
        calls=sorted(groups[node],key=lambda o:o.get("started_at",0))
        status,actor,attempt,duration=_node_info(data,node) if node is not None else ("","Task / planning",None,None)
        title=node or "Task / planning"
        html.append(f'<section class="trace-call-group" id="{_id(node)}"><div class="trace-call-heading">'
                    f'<strong>{_esc(title)}</strong><span>{_esc(actor)} · {_esc(status.replace("_"," ").title())}</span>'
                    f'<span>{len(calls)} operations</span></div><div class="trace-call-list">')
        if not calls:html.append('<p class="trace-viz-note">No detailed calls recorded for this node.</p>')
        for obs in calls[:100]:
            d=obs.get("data",{});recovered=retry_recovered(data,obs)
            color="#b45309" if recovered else _COLORS.get(obs.get("status"),"#64748b")
            display_status="RECOVERED BY RETRY" if recovered else obs.get("status","UNKNOWN")
            tags=[f'Attempt {d["attempt"]}' if d.get("attempt") is not None else "Task-level"]
            if obs.get("kind")=="generation":
                incoming=d.get("input_tokens");outgoing=d.get("output_tokens")
                tags.append(f'Tokens in {incoming if incoming is not None else "?"} / out {outgoing if outgoing is not None else "?"}')
            if recovered:tags.append("Original request: FAILED")
            if d.get("reused_result"):tags.append("Reused result")
            if obs.get("status")=="WAITING_APPROVAL":tags.append("Not executed · approval required")
            try:tags.append(datetime.fromtimestamp(obs["started_at"]).astimezone().strftime("%H:%M:%S"))
            except (KeyError,ValueError,TypeError,OverflowError,OSError):pass
            operation=obs.get("name","Unknown") + (" · "+str(d["path"]) if d.get("path") else "")
            technical=redact(json.dumps(d,ensure_ascii=False,indent=2,default=str))[:20000]
            html.append(f'<details class="trace-call"><summary><span class="trace-call-tag">{_esc(obs.get("kind","call"))}</span>'
                        f'<span class="call-operation">{_esc(operation)}</span>'
                        f'<span class="trace-call-tag">{_esc(d.get("actor_id","Unknown"))}</span>'
                        f'<span class="trace-call-state" style="--call-color:{color}">{_esc(display_status)}</span>'
                        f'<span>{_seconds(_duration(obs))}</span><span class="trace-call-meta">{_esc(" · ".join(tags))}</span></summary>')
            if d.get("error") and isinstance(d["error"],str):
                html.append(f'<p class="trace-call-error">{_esc(d["error"][:2000])}</p>')
            html.append(f'<pre>{escape(technical)}</pre></details>')
        if len(calls)>100:
            html.append('<p class="trace-viz-note">Showing the first 100 operations. Full records are available in Technical details.</p>')
        html.append("</div></section>")
    if not order:html.append('<p class="trace-viz-note">No model or tool calls recorded yet.</p>')
    return "".join(html)+"</div>"

def render_trace_visual(data):
    deps=_nodes(data)
    return _STYLE+'<div class="trace-viz">'+render_dependency_graph(data,deps)+render_calls(data,deps)+"</div>"
