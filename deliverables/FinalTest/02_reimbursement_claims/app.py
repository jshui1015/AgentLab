"""Offline reimbursement web app (Python standard library only).

Run:  python app.py            (default http://127.0.0.1:8000/)
Options: --db PATH  --host HOST  --port PORT
"""
import argparse
import html
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlparse
from urllib.request import Request, urlopen

import lending

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_DIR = os.path.join(BASE_DIR, "templates")
STATIC_DIR = os.path.join(BASE_DIR, "static")


def esc(value):
    return html.escape(str(value), quote=True)


def render(template_name, **context):
    with open(os.path.join(TEMPLATE_DIR, template_name), encoding="utf-8") as fh:
        page = fh.read()
    for key, value in context.items():
        page = page.replace("{{%s}}" % key, str(value))
    return page


def status_badge(status):
    return '<span class="badge badge-%s">%s</span>' % (esc(status), esc(status))


def mock_tag(is_mock):
    return ' <span class="badge badge-mock">MOCK DATA</span>' if is_mock else ""


def message_block(message="", warning=""):
    parts = []
    if message:
        parts.append('<p class="message">%s</p>' % esc(message))
    if warning:
        parts.append('<p class="warning">%s</p>' % esc(warning))
    return "\n".join(parts)


def member_options(selected=None):
    parts = []
    for m in lending.list_members(DB_PATH):
        sel = " selected" if m["id"] == selected else ""
        parts.append('<option value="%s"%s>%s</option>' % (esc(m["id"]), sel, esc(m["name"])))
    return "\n".join(parts)


def category_options():
    return "\n".join('<option value="%s">%s</option>' % (esc(c), esc(c)) for c in lending.CATEGORIES)


def member_claim_rows(claims):
    if not claims:
        return '<tr><td colspan="6">No claims yet.</td></tr>'
    rows = []
    for c in claims:
        rows.append(
            "<tr><td>%d</td><td>HKD %d</td><td>%s</td><td>%s</td><td>%s%s</td><td>%s</td></tr>"
            % (c["id"], c["amount_hkd"], esc(c["category"]), esc(c["expense_date"]),
               esc(c["purpose"]), mock_tag(c["is_mock"]), status_badge(c["status"]))
        )
    return "\n".join(rows)


def treasurer_claim_rows(claims, actions):
    if not claims:
        return '<tr><td colspan="7">No claims in this section.</td></tr>'
    rows = []
    for c in claims:
        buttons = []
        if actions and c["status"] == "waiting":
            buttons.append('<form method="post" action="/treasurer/action" class="inline">'
                           '<input type="hidden" name="claim_id" value="%d">'
                           '<input type="hidden" name="action" value="approve">'
                           '<button type="submit" class="approve">Approve</button></form>' % c["id"])
            buttons.append('<form method="post" action="/treasurer/action" class="inline">'
                           '<input type="hidden" name="claim_id" value="%d">'
                           '<input type="hidden" name="action" value="reject">'
                           '<button type="submit" class="reject">Reject</button></form>' % c["id"])
        elif actions and c["status"] == "approved":
            buttons.append('<form method="post" action="/treasurer/action" class="inline">'
                           '<input type="hidden" name="claim_id" value="%d">'
                           '<input type="hidden" name="action" value="pay">'
                           '<button type="submit" class="pay">Mark paid</button></form>' % c["id"])
        elif actions and c["status"] == "paid":
            buttons.append('<span class="muted">Paid - locked</span>')
        rows.append(
            "<tr><td>%d</td><td>%s</td><td>HKD %d</td><td>%s</td><td>%s</td><td>%s%s</td><td>%s</td></tr>"
            % (c["id"], esc(c["member_id"]), c["amount_hkd"], esc(c["category"]),
               esc(c["expense_date"]), esc(c["purpose"]), mock_tag(c["is_mock"]),
               " ".join(buttons) if buttons else status_badge(c["status"]))
        )
    return "\n".join(rows)


def render_index():
    members = lending.list_members(DB_PATH)
    member_rows = "\n".join(
        '<li><a href="/member?member_id=%s">%s</a>%s</li>' % (esc(m["id"]), esc(m["name"]), mock_tag(m["is_mock"]))
        for m in members
    )
    return render(
        "index.html",
        member_list=member_rows,
        budget=lending.BUDGET_HKD,
        max_waiting=lending.MAX_WAITING,
    )


def render_member(member_id, message="", error=""):
    members = lending.list_members(DB_PATH)
    if not member_id and members:
        member_id = members[0]["id"]
    member = lending.get_member(DB_PATH, member_id) if member_id else None
    if member is None:
        return render("member.html", member_options=member_options(), category_options=category_options(),
                      member_name="Unknown member", member_mock="", claims_rows="",
                      waiting_count=0, max_waiting=lending.MAX_WAITING,
                      message_block=message_block(message, error), selected_member=esc(member_id or ""))
    claims = lending.list_claims(DB_PATH, member_id=member["id"])
    waiting = sum(1 for c in claims if c["status"] == "waiting")
    return render(
        "member.html",
        member_options=member_options(member["id"]),
        category_options=category_options(),
        member_name=esc(member["name"]),
        member_mock=mock_tag(member["is_mock"]),
        claims_rows=member_claim_rows(claims),
        waiting_count=waiting,
        max_waiting=lending.MAX_WAITING,
        message_block=message_block(message, error),
        selected_member=esc(member["id"]),
    )


def render_treasurer(message="", warning=""):
    summary = lending.budget_summary(DB_PATH)
    waiting = lending.list_claims(DB_PATH, status="waiting")
    approved = lending.list_claims(DB_PATH, status="approved")
    paid = lending.list_claims(DB_PATH, status="paid")
    rejected = lending.list_claims(DB_PATH, status="rejected")
    return render(
        "manager.html",
        budget=summary["budget"],
        committed=summary["committed"],
        remaining=summary["remaining"],
        waiting_total=summary["waiting_total"],
        waiting_rows=treasurer_claim_rows(waiting, True),
        approved_rows=treasurer_claim_rows(approved, True),
        paid_rows=treasurer_claim_rows(paid, True),
        rejected_rows=treasurer_claim_rows(rejected, False),
        message_block=message_block(message, warning),
    )


class Handler(BaseHTTPRequestHandler):
    server_version = "ReimbursementApp/1.0"

    def log_message(self, fmt, *args):
        sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))

    def _send(self, status, body, content_type="text/html; charset=utf-8"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _read_form(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8") if length else ""
        return {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        if path == "/":
            self._send(200, render_index())
        elif path == "/member":
            member_id = query.get("member_id", [""])[0]
            self._send(200, render_member(member_id))
        elif path == "/treasurer":
            self._send(200, render_treasurer())
        elif path == "/static/style.css":
            try:
                with open(os.path.join(STATIC_DIR, "style.css"), "rb") as fh:
                    self._send(200, fh.read(), "text/css; charset=utf-8")
            except OSError:
                self._send(404, "Not found", "text/plain; charset=utf-8")
        else:
            self._send(404, "Not found", "text/plain; charset=utf-8")

    def do_POST(self):
        path = urlparse(self.path).path
        form = self._read_form()
        if path == "/member/claim":
            member_id = form.get("member_id", "")
            try:
                claim_id = lending.submit_claim(
                    DB_PATH, member_id, form.get("amount", ""), form.get("category", ""),
                    form.get("expense_date", ""), form.get("purpose", ""),
                )
            except lending.RuleError as exc:
                self._send(400, render_member(member_id, error=str(exc)))
                return
            self._send(200, render_member(member_id, message="Claim #%d submitted and is waiting for a decision." % claim_id))
        elif path == "/treasurer/action":
            action = form.get("action", "")
            try:
                claim_id = int(form.get("claim_id", ""))
            except ValueError:
                self._send(400, render_treasurer(warning="Invalid claim id."))
                return
            try:
                if action == "approve":
                    lending.approve_claim(DB_PATH, claim_id)
                    self._send(200, render_treasurer(message="Claim #%d approved." % claim_id))
                elif action == "reject":
                    lending.reject_claim(DB_PATH, claim_id)
                    self._send(200, render_treasurer(message="Claim #%d rejected." % claim_id))
                elif action == "pay":
                    lending.mark_paid(DB_PATH, claim_id)
                    self._send(200, render_treasurer(message="Claim #%d marked as paid." % claim_id))
                else:
                    self._send(400, render_treasurer(warning="Unknown action."))
            except lending.RuleError as exc:
                self._send(400, render_treasurer(warning=str(exc)))
        else:
            self._send(404, "Not found", "text/plain; charset=utf-8")


DB_PATH = lending.default_db_path()


def make_server(host, port, db_path):
    global DB_PATH
    DB_PATH = db_path
    lending.init_db(db_path)
    return ThreadingHTTPServer((host, port), Handler)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Offline student society reimbursement web app")
    parser.add_argument("--db", default=lending.default_db_path(), help="SQLite database path")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host")
    parser.add_argument("--port", type=int, default=8000, help="Bind port")
    args = parser.parse_args(argv)
    server = make_server(args.host, args.port, args.db)
    print("Reimbursement app running at http://%s:%d/ (database: %s)" % (args.host, args.port, args.db))
    print("Member view: /member   Treasurer view: /treasurer")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
