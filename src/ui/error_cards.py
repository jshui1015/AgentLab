"""Escaped, read-only failure cards for execution traces."""
import json
import re
from datetime import datetime
from html import escape
from src.observability.redaction import redact
from src.ui.trace_presentation import node_key, retry_recovered

_STYLE = """
<style>
.trace-errors{display:grid;gap:10px;max-height:560px;overflow:auto;padding:2px}
.trace-error-card{border:1px solid var(--border-color-primary,#ddd);
border-left:4px solid #d14343;border-radius:10px;padding:12px 14px;
background:var(--block-background-fill,#fff);color:var(--body-text-color,#222)}
.trace-error-card--historical{border-left-color:#b7791f}
.trace-error-top{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px}
.trace-error-top strong{font-size:14px}
.trace-error-badge{font-size:11px;border:1px solid currentColor;border-radius:20px;padding:2px 7px;color:#bd3737}
.trace-error-card--historical .trace-error-badge{color:#946015}
.trace-error-meta{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:12px;opacity:.8;margin-top:8px}
.trace-error-message{white-space:pre-wrap;overflow-wrap:anywhere;margin:10px 0;font-size:13px;line-height:1.5}
.trace-error-note{font-size:12px;opacity:.8;margin-top:6px}
.trace-error-card details{font-size:12px;margin-top:8px}
.trace-error-card pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:240px;overflow:auto}
.trace-error-empty{border:1px dashed var(--border-color-primary,#ddd);border-radius:10px;
padding:16px;color:var(--body-text-color-subdued,#666);font-size:13px}
</style>
"""

def _text(value):
    if isinstance(value, dict):
        text = value.get("text")
        if not text:
            return ""
        try:
            parsed = json.loads(text)
            text = parsed if isinstance(parsed,str) else text
        except (ValueError,TypeError):
            pass
        return redact(text)
    return redact(value) if value else ""

def summarize_error(reason, kind=""):
    lines=[line.strip() for line in reason.splitlines() if line.strip()]
    failures=[re.match(r"^(?:FAIL|ERROR):\s+(\S+)",line) for line in lines]
    test=next((match.group(1) for match in failures if match),None)
    exceptions=[line for line in lines if re.match(r"^[\w.]+(?:Error|Exception)(?::|$)",line)]
    if test:
        result=f"Test {test} failed."
        if exceptions:
            result += " " + exceptions[-1]
    elif kind == "generation" and "UNEXPECTED_EOF_WHILE_READING" in reason:
        result="Model connection closed unexpectedly during TLS/SSL communication."
    elif "Traceback (most recent call last)" in reason and exceptions:
        result=exceptions[-1]
    else:
        result=" ".join(lines)
    return result[:317]+"…" if len(result)>320 else result


def render_error_cards(data):
    errors = data.get("errors", [])
    if not errors:
        message = ("No failure records were found. Older runs may not contain detailed traces."
                   if not data.get("observations") else "No failures recorded in this trace.")
        return _STYLE + '<div class="trace-error-empty" role="status">' + message + '</div>'
    titles = {"generation":"Model request failed", "tool":"Tool execution failed",
              "protocol_error":"Invalid model action", "protocol":"Action processing failed",
              "agent":"Agent step failed", "verification":"Verification failed",
              "segment":"Task execution failed", "event":"Task event failed"}
    cards = []
    states = data.get("node_states",{})
    # Show recent failures first, retain every raw record in the existing details section.
    ordered = sorted(errors,key=lambda o:o.get("started_at",0),reverse=True)
    for item in ordered[:50]:
        d = item.get("data",{})
        node = node_key(data,d.get("subtask_id"))
        current = states.get(node,{})
        recovered = d.get('recovered') is True or retry_recovered(data,item)
        node_succeeded = current.get("status") == "SUCCEEDED"
        task_succeeded = node is None and data.get("metrics",{}).get("status") == "SUCCEEDED"
        historical = recovered or node_succeeded or task_succeeded
        status = item.get("status","FAILED")
        title = ("Execution interrupted" if status == "INTERRUPTED" else
                 "Execution outcome unknown" if status == "UNKNOWN" else titles.get(item.get("kind"),"Operation failed"))
        if d.get('failure_kind')=='testing_error':
            title='QA test error'
        elif d.get('failure_kind')=='implementation_defect':
            title='Implementation defect'
        elif d.get('failure_kind')=='environment_error':
            title='Execution environment error'
        badge = ("Recovered by retry" if recovered else
                 "Earlier failure · node now succeeded" if node_succeeded else
                 "Earlier failure · task now succeeded" if task_succeeded else status.replace("_"," ").title())
        reason = next((text for text in (_text(d.get("error")), _text(d.get("feedback")),
                                       _text(d.get("error_type"))) if text.strip()),
                      "No detailed error message was recorded. Inspect the related calls and technical details.")
        meta = [("Node",node or "Task / planning"),("Agent",d.get("actor_id") or "Unknown"),
                ("Attempt",d.get("attempt") if d.get("attempt") is not None else "N/A"),
                ("Operation",item.get("name","Unknown"))]
        if d.get("path"):
            meta.append(("File",d["path"]))
        try:
            stamp = datetime.fromtimestamp(item["started_at"]).astimezone().isoformat(timespec="seconds")
            meta.append(("Time",stamp))
        except (KeyError,ValueError,TypeError,OverflowError,OSError):
            pass
        if item.get("ended_at") is not None and not d.get("duration_unknown"):
            duration = max(0,item["ended_at"]-item["started_at"])
            meta.append(("Duration",f"{duration:.2f} s"))
        elif d.get("duration_unknown"):
            meta.append(("Duration","Unknown after interruption"))
        technical = redact(json.dumps(item,ensure_ascii=False,indent=2,default=str))[:20000]
        classes = "trace-error-card" + (" trace-error-card--historical" if historical else "")
        info = "".join(f'<span><b>{escape(k)}:</b> {escape(redact(v))}</span>' for k,v in meta)
        message = escape(summarize_error(reason,item.get("kind","")))
        full_error = ('<details><summary>Recorded error output</summary><pre>' + escape(reason) + '</pre></details>'
                      if message != escape(reason) else "")
        note = ('<p class="trace-error-note">A matching request later succeeded; the original failure is retained.</p>'
                if recovered else
                '<p class="trace-error-note">The task completed. A specific successful retry was not identified.</p>'
                if task_succeeded and not node_succeeded else "")
        cards.append(f'<article class="{classes}"><div class="trace-error-top">'
                     f'<strong>{escape(title)}</strong><span class="trace-error-badge">{escape(badge)}</span></div>'
                     f'<div class="trace-error-meta">{info}</div><p class="trace-error-message">{message}</p>'
                     + note + full_error + '<details><summary>Technical details</summary><pre>' + escape(technical) + '</pre></details></article>')
    count = f'<p class="trace-error-note">{len(errors)} failure records'
    count += " · showing the latest 50" if len(errors)>50 else ""
    count += "</p>"
    return _STYLE + count + '<div class="trace-errors">' + "".join(cards) + '</div>'
