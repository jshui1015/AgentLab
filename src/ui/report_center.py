"""Read-only report library and explicit exports for the open chat."""
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory

from src.application import report_library, run_review, runs, transcripts
from src.observability.redaction import redact
from src.ui import team_panel

CSS = """
#report-results {max-height:540px;overflow-y:auto}
#report-results label {width:100%;overflow-wrap:anywhere;padding:10px}
#report-results label:has(input:checked) {border-color:#7664df;background:var(--background-fill-secondary)}
#report-preview iframe {width:100%;height:540px;border:1px solid #dce1ed;border-radius:10px;background:white}
#report-preview {overflow-wrap:anywhere}
@media(max-width:760px){#report-results{max-height:190px}#report-preview iframe{height:460px}}
"""


class _StaticMarkup(HTMLParser):
    """Rebuild text, tables and report badges without external resources or actions."""
    tags = set("h1 h2 h3 h4 h5 h6 p div main span article time strong b i em small progress "
               "pre code blockquote ul ol li table thead tbody td th tr br hr".split())

    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = False

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "title"):
            self.skip = True
        elif tag in self.tags and not self.skip:
            kept = "".join(f' {k}="{escape(v)}"' for k, v in attrs
                           if k in ("class", "data-state", "max", "value") and v)
            self.parts.append(f"<{tag}{kept}>")

    def handle_endtag(self, tag):
        if tag in ("style", "script", "title"):
            self.skip = False
        elif tag in self.tags and not self.skip:
            self.parts.append(f"</{tag}>")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(escape(data))


def standalone(row):
    if row.source:
        markup = redact(report_library.document(row))
        if row.source.endswith(".md"):
            from markdown_it import MarkdownIt
            markup = MarkdownIt("commonmark", {"html": False}).enable("table").render(markup)
        elif row.source.endswith(".json"):
            markup = f"<pre>{escape(markup)}</pre>"
    else:
        team, _ = run_review.review(row.run_id)
        markup = team_panel.report_html(runs.get_run_status(row.run_id), team)
    safe = _StaticMarkup()
    safe.feed(markup)
    safe.close()
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{escape(row.title)}</title><style>{team_panel.CSS}
body{{max-width:950px;margin:auto;padding:20px;font:14px/1.6 system-ui;color:#17223b;overflow-wrap:anywhere}}
header{{color:#5544b8;font-weight:600}}table{{border-collapse:collapse;display:block;overflow:auto}}
td,th{{border:1px solid #dce1ed;padding:6px;text-align:left}}pre{{white-space:pre-wrap}}
.al-team .al-events{{max-height:none;overflow:visible}}</style>
<header>{escape(row.group)} · {escape(row.title)} · {escape(row.verdict)} {escape(row.date)}</header>
{''.join(safe.parts)}</html>"""


def _download(gr, button, filename, write):
    from gradio.processing_utils import save_file_to_cache
    with TemporaryDirectory() as directory:
        path = Path(directory) / filename
        write(path)
        return gr.update(value=save_file_to_cache(path, button.GRADIO_CACHE), visible=True)


def add_library(gr):
    rows = gr.State([])
    with gr.Accordion("Test reports", open=False, elem_id="report-library") as library:
        with gr.Row():
            group = gr.Dropdown(["All", *report_library.GROUPS], value="All", label="Collection")
            verdict = gr.Dropdown(["All"], value="All", label="Delivery", interactive=True)
            query = gr.Textbox(label="Search reports", placeholder="Task, run ID or file name", scale=2)
            refresh = gr.Button("Refresh reports", size="sm", scale=0)
        with gr.Row():
            with gr.Column(scale=1, min_width=240):
                count = gr.Markdown()
                results = gr.Radio([], label="Reports", interactive=True, show_label=False, elem_id="report-results")
            with gr.Column(scale=3, min_width=300):
                preview = gr.HTML(elem_id="report-preview", container=False)
                download = gr.DownloadButton("Download report", visible=False, size="sm")
                gr.Markdown("Archived reports cannot restore chat history. Open a saved chat and choose **Export conversation** to get its messages.")

    def select(items, key):
        row = next((r for r in items if r.key == key), None)
        hide = gr.update(visible=False, value=None)
        if not row:
            return "No matches. Try another collection or search term.", hide
        if row.verdict == "Missing":
            return f"<strong>{escape(row.title)}</strong><p>No report archived. Outcome unknown.</p>", hide
        try:
            html = standalone(row)
            link = _download(gr, download, f"AgentLab-{row.run_id[:8] or 'report'}.html",
                             lambda path: path.write_text(html, encoding="utf-8"))
            return f'<iframe title="Test report" sandbox="" srcdoc="{escape(html)}"></iframe>', link
        except (ValueError, OSError, KeyError, TypeError, AttributeError):
            return "Report unavailable. Refresh the list to check for changes.", hide

    def filter_rows(items, scope, status, term):
        matches = report_library.search(items, scope, status, term)
        choices = [(f"{r.title} · {r.verdict}", r.key) for r in matches]
        selected = matches[0].key if matches else None
        missing = sum(r.verdict in ("Missing", "Unavailable") for r in matches)
        summary = f"**{len(matches) - missing} reports** · {missing} unavailable"
        return summary, gr.update(choices=choices, value=selected), *select(matches, selected)

    def reload_rows(scope, status, term):
        items = report_library.catalog()
        options = ["All", *sorted({r.verdict for r in items})]
        status = status if status in options else "All"
        return items, gr.update(choices=options, value=status), *filter_rows(items, scope, status, term)

    inputs = [group, verdict, query]
    outputs = [count, results, preview, download]
    gr.on([library.expand, refresh.click], reload_rows, inputs, [rows, verdict, *outputs], api_visibility="private")
    gr.on([group.input, verdict.input, query.change], filter_rows, [rows, *inputs], outputs,
          trigger_mode="always_last", api_visibility="private")
    results.input(select, [rows, results], [preview, download], api_visibility="private")


def add_transcript(gr, group_state, session_id, history):
    with gr.Accordion("Export conversation", open=False, elem_id="conversation-export"):
        gr.Markdown("Save this chat and linked approvals as HTML and JSON. Direct messages and attachment files are excluded. "
                    "Check for sensitive text before sharing.")
        work = gr.Checkbox(value=True, label="Include agent coordination and reviews")
        with gr.Row():
            prepare = gr.Button("Prepare export", size="sm")
            download = gr.DownloadButton("Download conversation ZIP", visible=False, size="sm")
        summary = gr.Markdown()

    def clear():
        return "", gr.update(value=None, visible=False)

    def build(group, session, include_work, request: gr.Request):
        try:
            data = transcripts.collect(client_host=getattr(request.client, "host", None),
                                       group_id=group["id"] if group else "",
                                       session_id="" if group else (session or "").strip(),
                                       include_work=include_work)
            link = _download(gr, download, f"AgentLab-chat-{data['conversation_id'][:8]}.zip",
                             lambda path: transcripts.export(path, data))
            note = f"**{len(data['messages'])} records** · {len(data['run_ids'])} linked runs"
            return "  \n".join([note, *data["warnings"]]), link
        except (ValueError, OSError, KeyError, TypeError, AttributeError):
            return "Open a saved conversation with messages on the computer hosting AgentLab.", clear()[1]

    outputs = [summary, download]
    prepare.click(build, [group_state, session_id, work], outputs, api_visibility="private")
    gr.on([history.change, group_state.change, session_id.change, work.input], clear, [], outputs,
          queue=False, api_visibility="private")
