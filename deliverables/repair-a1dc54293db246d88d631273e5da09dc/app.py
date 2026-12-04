"""Local workshop registration web app (Python standard library only).

Run with:  python app.py
Then open: http://127.0.0.1:8000/
"""

import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from db import RegistrationError, WorkshopDB

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_DIR = os.path.join(BASE_DIR, "templates")
STATIC_DIR = os.path.join(BASE_DIR, "static")
HOST = "127.0.0.1"
PORT = int(os.environ.get("PORT", "8000"))

CONTENT_TYPES = {
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".png": "image/png",
    ".svg": "image/svg+xml",
}

TOKEN_RE = re.compile(r"{{\s*([^}]+?)\s*}}")


def escape(value):
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def render(template_name, **context):
    """Minimal template renderer: {{ key }} substitution plus {{ key|e }} escaping.

    Substitution is single-pass, so injected HTML fragments are never re-scanned
    for tokens.
    """
    path = os.path.join(TEMPLATE_DIR, template_name)
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()

    def replace(match):
        key = match.group(1).strip()
        do_escape = False
        if "|" in key:
            key, filt = [p.strip() for p in key.split("|", 1)]
            do_escape = filt == "e"
        value = context.get(key, "")
        value = "" if value is None else str(value)
        return escape(value) if do_escape else value

    return TOKEN_RE.sub(replace, text)


def session_rows_html(sessions):
    rows = []
    for s in sessions:
        if s["full"]:
            state = '<span class="badge full">FULL</span>'
        else:
            state = '<span class="badge open">Open</span>'
        rows.append(
            "<tr>"
            '<td><a href="/session/{id}">{title}</a></td>'
            "<td>{confirmed} / {capacity}</td>"
            "<td>{waiting}</td>"
            "<td>{state}</td>"
            "</tr>".format(
                id=s["id"],
                title=escape(s["title"]),
                confirmed=s["confirmed"],
                capacity=s["capacity"],
                waiting=s["waiting"],
                state=state,
            )
        )
    return "\n".join(rows)


def participant_lists_html(participants):
    session_id = participants["session_id"]
    confirmed = participants["confirmed"]
    waiting = participants["waiting"]
    conf_rows = []
    for p in confirmed:
        checked = "Yes" if p["checked_in"] else "No"
        conf_rows.append(
            "<tr><td>{pos}</td><td>{member}</td><td>{checked}</td>"
            '<td><form method="post" action="/organizer/checkin">'
            '<input type="hidden" name="session_id" value="{sid}">'
            '<input type="hidden" name="member" value="{member_attr}">'
            '<button type="submit">Check in</button></form></td></tr>'.format(
                pos=p["position"],
                member=escape(p["member"]),
                member_attr=escape(p["member"]),
                checked=checked,
                sid=session_id,
            )
        )
    wait_rows = []
    for p in waiting:
        wait_rows.append(
            "<tr><td>{pos}</td><td>{member}</td></tr>".format(
                pos=p["position"], member=escape(p["member"])
            )
        )
    return (
        "<h3>Confirmed ({c})</h3>"
        "<table><thead><tr><th>#</th><th>Member</th><th>Checked in</th><th>Action</th></tr></thead>"
        "<tbody>{conf}</tbody></table>"
        "<h3>Waiting list ({w})</h3>"
        "<table><thead><tr><th>#</th><th>Member</th></tr></thead>"
        "<tbody>{wait}</tbody></table>"
    ).format(
        c=len(confirmed),
        w=len(waiting),
        conf="\n".join(conf_rows) or '<tr><td colspan="4">No confirmed participants.</td></tr>',
        wait="\n".join(wait_rows) or '<tr><td colspan="2">No one on the waiting list.</td></tr>',
    )


class Handler(BaseHTTPRequestHandler):
    server_version = "WorkshopApp/1.0"

    # -- helpers -------------------------------------------------------------
    def _send(self, status, body, content_type="text/html; charset=utf-8"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status, payload):
        self._send(status, json.dumps(payload), "application/json; charset=utf-8")

    def _db(self):
        return WorkshopDB(self.server.db_path)

    def _read_form(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8") if length else ""
        return {k: v[0] for k, v in parse_qs(raw).items()}

    def log_message(self, fmt, *args):
        pass

    # -- routing -------------------------------------------------------------
    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        try:
            if path == "/":
                return self._index()
            if path == "/organizer":
                return self._organizer()
            if path.startswith("/static/"):
                return self._static(path)
            m = re.fullmatch(r"/session/(\d+)", path)
            if m:
                return self._session(int(m.group(1)), query)
            m = re.fullmatch(r"/api/sessions/(\d+)/status", path)
            if m:
                return self._api_status(int(m.group(1)), query)
            if path == "/api/sessions":
                with self._db() as db:
                    return self._json(200, {"sessions": db.list_sessions()})
            return self._send(404, "<h1>404 Not Found</h1>")
        except Exception as exc:  # pragma: no cover - defensive
            return self._send(500, "<h1>Server error</h1><p>%s</p>" % escape(exc))

    def do_POST(self):
        path = urlparse(self.path).path
        form = self._read_form()
        try:
            if path == "/register":
                return self._register(form)
            if path == "/cancel":
                return self._cancel(form)
            if path == "/organizer/checkin":
                return self._checkin(form)
            return self._send(404, "<h1>404 Not Found</h1>")
        except Exception as exc:  # pragma: no cover - defensive
            return self._send(500, "<h1>Server error</h1><p>%s</p>" % escape(exc))

    # -- pages ---------------------------------------------------------------
    def _index(self):
        with self._db() as db:
            sessions = db.list_sessions()
        html = render(
            "index.html",
            session_rows=session_rows_html(sessions),
            session_count=len(sessions),
        )
        return self._send(200, html)

    def _session(self, session_id, query):
        with self._db() as db:
            session = db.get_session(session_id)
            if session is None:
                return self._send(404, "<h1>Session not found</h1>")
            participants = db.participants(session_id)
            participants["session_id"] = session_id
            member = query.get("member", "")
            status = db.member_status(session_id, member) if member else None
        confirmed = len(participants["confirmed"])
        if status:
            if status["status"] == "confirmed":
                status_html = (
                    '<p class="status confirmed">You are <strong>confirmed</strong> (place #%d).</p>'
                    % status["position"]
                )
            else:
                status_html = (
                    '<p class="status waiting">You are on the <strong>waiting list</strong> (position #%d).</p>'
                    % status["position"]
                )
        elif member:
            status_html = (
                '<p class="status none">Member \'%s\' is not registered for this session.</p>'
                % escape(member)
            )
        else:
            status_html = ""
        html = render(
            "session.html",
            session_id=session_id,
            title=session["title"],
            description=session["description"],
            capacity=session["capacity"],
            confirmed=confirmed,
            waiting=len(participants["waiting"]),
            full="FULL" if confirmed >= session["capacity"] else "Open",
            member=member,
            status_html=status_html,
            participant_lists=participant_lists_html(participants),
        )
        return self._send(200, html)

    def _organizer(self):
        with self._db() as db:
            sessions = db.list_sessions()
            blocks = []
            for s in sessions:
                participants = db.participants(s["id"])
                participants["session_id"] = s["id"]
                blocks.append(
                    '<section class="card"><h2>{title}</h2>'
                    "<p>Capacity {capacity} &middot; Confirmed {confirmed} &middot; Waiting {waiting}</p>"
                    "{lists}</section>".format(
                        title=escape(s["title"]),
                        capacity=s["capacity"],
                        confirmed=s["confirmed"],
                        waiting=s["waiting"],
                        lists=participant_lists_html(participants),
                    )
                )
        html = render("organizer.html", session_blocks="\n".join(blocks))
        return self._send(200, html)

    def _static(self, path):
        rel = path[len("/static/"):]
        safe = os.path.normpath(rel).replace("\\", "/")
        if safe.startswith("..") or os.path.isabs(safe):
            return self._send(403, "<h1>Forbidden</h1>")
        full = os.path.join(STATIC_DIR, safe)
        if not os.path.isfile(full):
            return self._send(404, "<h1>Not found</h1>")
        ext = os.path.splitext(full)[1].lower()
        with open(full, "rb") as fh:
            data = fh.read()
        return self._send(200, data, CONTENT_TYPES.get(ext, "application/octet-stream"))

    # -- actions -------------------------------------------------------------
    def _register(self, form):
        session_id = int(form.get("session_id", "0"))
        member = form.get("member", "")
        with self._db() as db:
            try:
                db.register(session_id, member)
            except RegistrationError as exc:
                return self._send(400, render("error.html", message=str(exc)))
        return self._redirect("/session/%d?member=%s" % (session_id, member.strip()))

    def _cancel(self, form):
        session_id = int(form.get("session_id", "0"))
        member = form.get("member", "")
        with self._db() as db:
            try:
                db.cancel(session_id, member)
            except RegistrationError as exc:
                return self._send(400, render("error.html", message=str(exc)))
        return self._redirect("/session/%d?member=%s" % (session_id, member.strip()))

    def _checkin(self, form):
        session_id = int(form.get("session_id", "0"))
        member = form.get("member", "")
        with self._db() as db:
            try:
                db.check_in(session_id, member)
            except RegistrationError as exc:
                return self._send(400, render("error.html", message=str(exc)))
        return self._redirect("/organizer")

    def _api_status(self, session_id, query):
        member = query.get("member", "")
        with self._db() as db:
            if db.get_session(session_id) is None:
                return self._json(404, {"error": "Session not found"})
            status = db.member_status(session_id, member)
        if status is None:
            return self._json(200, {"session_id": session_id, "member": member, "status": "none"})
        return self._json(200, {"session_id": session_id, "member": member, **status})

    def _redirect(self, location):
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()


def create_server(host=HOST, port=PORT, db_path=None):
    server = ThreadingHTTPServer((host, port), Handler)
    server.db_path = db_path or os.environ.get("WORKSHOP_DB") or os.path.join(BASE_DIR, "workshops.db")
    with WorkshopDB(server.db_path) as db:
        db.seed_if_empty()
    return server


def main():
    server = create_server()
    print("Workshop registration app running at http://%s:%d/" % (HOST, server.server_address[1]))
    print("Organizer view: http://%s:%d/organizer" % (HOST, server.server_address[1]))
    print("Database file: %s" % server.db_path)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
