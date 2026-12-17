"""Live assignments, local event playback and a standalone, script-free report."""
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

from src.application import runs, run_review
from src.evaluation.validation_summary import verified
from src.observability.redaction import redact
from src.ui.run_summary import _duration

CSS = """
.al-team {font:13px/1.5 system-ui,sans-serif;color:var(--body-text-color,#17223b);overflow-wrap:anywhere}
.al-team .al-top,.al-team .al-row,.al-team .al-controls {display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap}
.al-team .al-top {font-size:14px;margin:8px 0}
.al-team .al-row {border-top:1px solid var(--border-color-primary,#e2e8f0);padding:8px 0}
.al-team .al-focus strong {color:#6554ce;text-decoration:underline;text-underline-offset:4px}\n.al-team .al-node {flex-basis:100%;font-size:12px}
.al-team small {color:var(--body-text-color-subdued,#52627a);font-size:11px}
.al-team progress {width:100%;accent-color:#6554ce;height:8px;display:block;margin-bottom:8px}
.al-team .al-state {display:inline-block;font-size:11px;font-weight:600;border-radius:6px;background:#eef2ff;color:#4338ca;padding:1px 6px}
.al-team .al-state[data-state="SUCCEEDED"] {color:#166534;background:#dcfce7}
.al-team .al-state[data-state="FAILED"] {color:#991b1b;background:#fee2e2}
.al-team .al-controls button {padding:5px 9px;color:#4338ca;border:1px solid #c7d2fe;background:#eef2ff;border-radius:7px;cursor:pointer}
.al-team .al-controls input {flex:1;min-width:65px;width:70px;accent-color:#6554ce}
.al-team .al-events {margin-top:8px;max-height:185px;overflow:auto}
.al-team .al-event {padding:5px 7px;border-left:2px solid #ccd4ec;font-size:12px}
.al-team .al-event[aria-current="step"] {border-color:#6554ce;background:#eef2ff;color:#312e81}
.al-team .al-event[aria-current="step"] small {color:#475569}
.al-team .al-event time {display:inline-block;min-width:52px;font-variant-numeric:tabular-nums}
"""

PLAYBACK = """
    const bindReplay = (event) => {
        const control = event.target.closest?.('[data-playback]');
        if (!control || (event.type === 'input') !== (control.tagName === 'INPUT')) return;
        const panel = control.closest('.al-team');
        if (!panel) return;
        const slider = panel.querySelector('input');
        const play = panel.querySelector('[data-playback="play"]');
        const list = panel.querySelector('.al-events');
        const rows = list.children;
        const stop = () => {
            clearInterval(panel.playTimer);
            panel.playTimer = null;
            play.textContent = 'Play';
        };
        const show = (i) => {
            slider.value = i;
            i = Number(slider.value);
            list.querySelector('[aria-current]')?.removeAttribute('aria-current');
            rows[i].setAttribute('aria-current', 'step');
            const who = rows[i].querySelector('b').textContent;
            panel.querySelectorAll('.al-row').forEach(row => {
                row.classList.toggle('al-focus', row.querySelector('strong')?.textContent === who);
            });
            list.scrollTop += rows[i].getBoundingClientRect().top - list.getBoundingClientRect().top - 45;
            panel.querySelector('output').textContent = (i+1) + ' / ' + rows.length;
            if (i === rows.length - 1) stop();
        };
        const playing = !!panel.playTimer;
        stop();
        if (control === play) {
            if (playing) return;
            if (+slider.value === rows.length - 1) show(0);
            play.textContent = 'Pause';
            panel.playTimer = setInterval(() => {
                if (!panel.isConnected) return stop();
                show(+slider.value + 1);
            }, 1000);
        } else show(+slider.value + Number(control.dataset.playback));
    };
    document.addEventListener('click', bindReplay);
    document.addEventListener('input', bindReplay);
"""


def _safe(value):
    return escape(redact(str(value)))


def _state(status):
    return f'<span class="al-state" data-state="{_safe(status)}">{_safe(status.replace("_", " ").title())}</span>'


def render_team(team, *, interactive=True):
    total, done = team["total"], team["done"]
    parts = ['<div class="al-team">', '<div class="al-top"><strong>Team activity</strong>',
             f'<span>{done} / {total} tasks passed</span></div>',
             f'<progress aria-label="Passed tasks" value="{done}" max="{max(total,1)}"></progress>']
    for actor, nodes in team["agents"].items():
        usage = team["usage"].get(actor)
        stats = ""
        if usage:
            calls, incoming, outgoing = usage
            tokens = f"{incoming + outgoing:,} tokens" if None not in (incoming, outgoing) else "tokens unknown"
            stats = f"{calls} calls · {tokens}"
        parts.append(f'<div class="al-row"><strong>{_safe(actor)}</strong><small>{stats}</small>')
        for node in nodes:
            deps = ", ".join(node.get("dependencies") or [])
            after = f' · after {_safe(deps)}' if deps else ""
            parts.append(f'<div class="al-node">{_state(node["status"])} {_safe(node["id"])} '
                         f'<small>×{int(node.get("attempt_count") or 0)}{after}</small></div>')
        if not nodes:
            parts.append('<small>Coordination</small>' if actor != 'Unassigned' else '<small>No actor recorded</small>')
        parts.append('</div>')
    events = team["events"]
    if events:
        parts.append('<div class="al-top"><strong>Timeline</strong></div>')
        if interactive and len(events) > 1:
            parts.append(f'''<div class="al-controls">
                <button type="button" data-playback="-1" aria-label="Previous event">‹</button>
                <button type="button" data-playback="play">Play</button>
                <button type="button" data-playback="1" aria-label="Next event">›</button>
                <input aria-label="Replay position" type="range" min="0" max="{len(events)-1}" value="0" data-playback="0">
                <output>1 / {len(events)}</output></div>''')
        parts.append('<div class="al-events">')
        for i, event in enumerate(events):
            attr = ' aria-current="step"' if interactive and not i else ""
            attempt = f' #{_safe(event["attempt"])}' if event["attempt"] else ""
            parts.append(f'<div class="al-event"{attr}><time>+{event["seconds"]:.1f}s</time>'
                         f'<b>{_safe(event["actor"])}</b> · {event["action"]}{attempt} '
                         f'{_safe(event["node"])} <small>{_safe(event["status"])}</small></div>')
        parts.append('</div>')
    return "".join(parts) + "</div>"


def report_html(snapshot, team):
    timing = snapshot.get("timing") or {}
    validation = snapshot["validation_summary"]
    layers = "".join(f'<div class="al-row">{_safe(key.replace("_", " ").title())}{_state(info["status"])}</div>'
                     for key, info in validation.get("layers", {}).items())
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AgentLab · Run report</title><style>{CSS}
body{{max-width:760px;margin:32px auto;padding:0 20px}}.al-team .al-events{{max-height:none;overflow:visible}}
</style><main class="al-team"><h1>AgentLab · Run report</h1>
Run {_safe(snapshot["run_id"])} · {_safe(timing.get("started_at") or "Start time unknown")}
<h2>Delivery {_state(validation["delivery_status"])}</h2>
Workflow {_state(snapshot["status"])} · Total {_duration(timing.get("total_elapsed_seconds"))}
 · Active {_duration(timing.get("active_elapsed_seconds"))} · Human wait {_duration(timing.get("human_wait_elapsed_seconds"))}
 · Request wait (sum) {_duration(timing.get("human_request_seconds_sum"))}
{layers}<h2>Execution</h2>{render_team(team, interactive=False)}
<p>Only recorded checks and model usage are shown. The report excludes prompts, messages and file contents.</p></main></html>"""


def add_team_panel(gr, run_id, history, workspace_timer):
    from gradio.processing_utils import save_file_to_cache
    with gr.Accordion("Team & replay", open=True, visible=False) as panel:
        display = gr.HTML(container=False)
        with gr.Row():
            report = gr.DownloadButton("Run report", size="sm", visible=False)
            package = gr.DownloadButton("Verified ZIP", size="sm", visible=False)
        note = gr.Markdown(visible=False)

    def update(selected):
        hide = gr.update(visible=False, value=None)
        if not selected:
            return gr.update(visible=False), "", hide, hide, hide
        show = gr.update(visible=True)
        try:
            team, saved = run_review.review(selected)
            if not saved:
                return show, "Waiting for the first checkpoint…", hide, hide, hide
            view = render_team(team)
            if (saved.get("timing") or {}).get("status") not in run_review.TERMINAL:
                return show, view, hide, hide, hide
            snapshot = runs.get_run_status(selected)
            html = report_html(snapshot, team)
            with TemporaryDirectory() as directory:
                target = Path(directory) / f"AgentLab-{selected[:8]}.html"
                target.write_text(html, encoding="utf-8")
                link = gr.update(value=save_file_to_cache(target, report.GRADIO_CACHE), visible=True)
                if not verified(snapshot):
                    return show, view, link, hide, gr.update(visible=True, value="Verified ZIP requires a passing delivery check.")
                try:
                    bundle = target.with_suffix(".zip")
                    run_review.export_zip(bundle, runs.get_run_workspace(selected), snapshot, saved, html)
                    download = gr.update(value=save_file_to_cache(bundle, package.GRADIO_CACHE), visible=True)
                except (OSError, ValueError):
                    return show, view, link, hide, gr.update(visible=True, value="ZIP unavailable. The original outputs could not be confirmed.")
                return show, view, link, download, hide
        except (OSError, ValueError, KeyError):
            return show, "Team activity unavailable for this run.", hide, hide, hide

    gr.on([run_id.change, history.change, workspace_timer.tick], update, run_id,
          [panel, display, report, package, note], show_progress="hidden", trigger_mode="always_last",
          api_visibility="private")
