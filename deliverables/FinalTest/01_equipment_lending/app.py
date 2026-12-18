"""Local web UI for the offline equipment lending application (stdlib only)."""

from __future__ import annotations

import argparse
import html
import os
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from lending import LendingError, LendingService

DEFAULT_DB = Path(__file__).resolve().parent / "lending.db"

PAGE_STYLE = """
body { font-family: system-ui, sans-serif; margin: 2rem; max-width: 60rem; }
header { border-bottom: 2px solid #333; margin-bottom: 1.5rem; }
table { border-collapse: collapse; width: 100%; margin-bottom: 1.5rem; }
th, td { border: 1px solid #bbb; padding: 0.4rem 0.6rem; text-align: left; }
th { background: #f0f0f0; }
.error { color: #a00; font-weight: bold; }
.notice { color: #060; font-weight: bold; }
.overdue { color: #a00; font-weight: bold; }
"""


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def render_page(service: LendingService, message: str = "", error: str = "") -> str:
    today = date.today()
    items = service.list_items()
    available = [i for i in items if i.status == "available"]
    outstanding = service.outstanding_loans()

    parts: list[str] = []
    parts.append("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>")
    parts.append("<title>Equipment Lending</title>")
    parts.append(f"<style>{PAGE_STYLE}</style></head><body>")
    parts.append("<header><h1>Equipment Lending</h1>")
    parts.append("<nav><a href='#available'>Available Items</a> | ")
    parts.append("<a href='#outstanding'>Outstanding Loans</a> | ")
    parts.append("<a href='#inventory'>Inventory</a></nav></header>")

    if message:
        parts.append(f"<p class='notice'>{_esc(message)}</p>")
    if error:
        parts.append(f"<p class='error'>{_esc(error)}</p>")

    parts.append("<h2 id='available'>Available Items</h2>")
    if available:
        parts.append("<table><tr><th>ID</th><th>Category</th><th>Label</th><th>Borrow</th></tr>")
        for item in available:
            parts.append(
                "<tr>"
                f"<td>{_esc(item.item_id)}</td><td>{_esc(item.category)}</td>"
                f"<td>{_esc(item.label)}</td>"
                "<td><form method='post' action='/borrow'>"
                f"<input type='hidden' name='item_id' value='{_esc(item.item_id)}'>"
                "<input name='member' placeholder='Member name' required> "
                "<button type='submit'>Borrow for 7 days</button></form></td>"
                "</tr>"
            )
        parts.append("</table>")
    else:
        parts.append("<p>No items are currently available.</p>")

    parts.append("<h2 id='outstanding'>Outstanding Loans</h2>")
    if outstanding:
        parts.append(
            "<table><tr><th>Loan</th><th>Item</th><th>Member</th><th>Borrowed</th>"
            "<th>Due</th><th>Status</th><th>Action</th></tr>"
        )
        for loan in outstanding:
            overdue = loan.is_overdue(today)
            status = "<span class='overdue'>Overdue</span>" if overdue else "On time"
            parts.append(
                "<tr>"
                f"<td>{loan.loan_id}</td><td>{_esc(loan.item_id)}</td>"
                f"<td>{_esc(loan.member)}</td><td>{loan.borrowed_on.isoformat()}</td>"
                f"<td>{loan.due_on.isoformat()}</td><td>{status}</td>"
                "<td><form method='post' action='/return'>"
                f"<input type='hidden' name='loan_id' value='{loan.loan_id}'>"
                "<button type='submit'>Record return</button></form></td>"
                "</tr>"
            )
        parts.append("</table>")
    else:
        parts.append("<p>No outstanding loans.</p>")

    parts.append("<h2 id='inventory'>Inventory</h2>")
    parts.append("<table><tr><th>ID</th><th>Category</th><th>Label</th><th>Status</th><th>Manager action</th></tr>")
    for item in items:
        if item.status == "available":
            action = (
                "<form method='post' action='/maintenance'>"
                f"<input type='hidden' name='item_id' value='{_esc(item.item_id)}'>"
                "<button type='submit'>Mark under maintenance</button></form>"
            )
        elif item.status == "maintenance":
            action = (
                "<form method='post' action='/clear-maintenance'>"
                f"<input type='hidden' name='item_id' value='{_esc(item.item_id)}'>"
                "<button type='submit'>Return to service</button></form>"
            )
        else:
            action = "On loan"
        parts.append(
            "<tr>"
            f"<td>{_esc(item.item_id)}</td><td>{_esc(item.category)}</td>"
            f"<td>{_esc(item.label)}</td><td>{_esc(item.status)}</td><td>{action}</td>"
            "</tr>"
        )
    parts.append("</table></body></html>")
    return "".join(parts)


def make_handler(db_path: str | Path):
    """Build a request handler bound to the given SQLite database path."""

    class Handler(BaseHTTPRequestHandler):
        server_version = "EquipmentLending/1.0"

        def log_message(self, fmt: str, *args: object) -> None:  # keep test output quiet
            pass

        def _send(self, status: int, body: str) -> None:
            data = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _redirect(self, location: str) -> None:
            self.send_response(303)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if path not in ("/", "/index.html"):
                self._send(404, "<h1>Not found</h1>")
                return
            with LendingService(db_path) as service:
                self._send(200, render_page(service))

        def do_POST(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length).decode("utf-8")
            form = {k: v[0] for k, v in parse_qs(raw).items()}
            message = ""
            error = ""
            try:
                with LendingService(db_path) as service:
                    if path == "/borrow":
                        loan = service.borrow(form.get("member", ""), form.get("item_id", ""))
                        message = (
                            f"Borrowed {loan.item_id} to {loan.member}; due {loan.due_on.isoformat()}."
                        )
                    elif path == "/return":
                        loan = service.return_item(int(form.get("loan_id", "0")))
                        message = f"Recorded return of {loan.item_id} by {loan.member}."
                    elif path == "/maintenance":
                        item = service.mark_maintenance(form.get("item_id", ""))
                        message = f"{item.item_id} is now under maintenance."
                    elif path == "/clear-maintenance":
                        item = service.clear_maintenance(form.get("item_id", ""))
                        message = f"{item.item_id} is available again."
                    else:
                        self._send(404, "<h1>Not found</h1>")
                        return
            except (LendingError, ValueError) as exc:
                error = str(exc)
            with LendingService(db_path) as service:
                self._send(200, render_page(service, message=message, error=error))

    return Handler


def create_server(db_path: str | Path, host: str = "127.0.0.1", port: int = 8000) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(db_path))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline equipment lending application")
    parser.add_argument("--db", default=os.environ.get("LENDING_DB", str(DEFAULT_DB)))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)
    server = create_server(args.db, args.host, args.port)
    print(f"Equipment Lending running at http://{args.host}:{args.port}/ (database: {args.db})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
