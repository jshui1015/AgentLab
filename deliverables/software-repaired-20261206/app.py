"""Shared meeting room booking web application (Flask + SQLite).

Routes
------
GET  /                       availability page for a date (default today)
POST /book                   create a booking (form)
POST /bookings/<id>/cancel   cancel a booking (form)
GET  /dashboard              manager dashboard with date-range metrics

All conflict prevention lives in db.py (UNIQUE(room_id, slot_start) inside a
transaction), so the server is the single source of truth for every user.
"""

import os
from datetime import date, datetime, timedelta

from flask import Flask, redirect, render_template, request, url_for

import db

DEFAULT_RANGE_DAYS = 30


def create_app(db_path=None):
    app = Flask(__name__)
    app.config["DB_PATH"] = db_path or db.get_db_path()
    db.init_db(app.config["DB_PATH"])

    def _today():
        return date.today().isoformat()

    def _parse_date_arg(value):
        if not value:
            return _today()
        try:
            return datetime.strptime(value.strip(), "%Y-%m-%d").date().isoformat()
        except (ValueError, AttributeError):
            return _today()

    def _render(selected_date, error=None, status=200, form=None):
        path = app.config["DB_PATH"]
        rooms = db.list_rooms(path)
        availability = db.get_availability(selected_date, path)
        bookings = db.get_bookings_for_date(selected_date, path)
        return (
            render_template(
                "index.html",
                rooms=rooms,
                slots=db.day_slots(),
                availability=availability,
                bookings=bookings,
                selected_date=selected_date,
                today=_today(),
                error=error,
                form=form or {},
                day_start=db.DAY_START.strftime("%H:%M"),
                day_end=db.DAY_END.strftime("%H:%M"),
            ),
            status,
        )

    @app.route("/", methods=["GET"])
    def index():
        return _render(_parse_date_arg(request.args.get("date")))

    @app.route("/book", methods=["POST"])
    def book():
        form = {
            "room_id": request.form.get("room_id", ""),
            "date": request.form.get("date", ""),
            "start": request.form.get("start", ""),
            "end": request.form.get("end", ""),
            "booker": request.form.get("booker", ""),
        }
        selected_date = _parse_date_arg(form["date"])
        try:
            db.create_booking(
                form["room_id"],
                form["booker"],
                form["date"],
                form["start"],
                form["end"],
                app.config["DB_PATH"],
            )
        except db.ConflictError as exc:
            return _render(selected_date, error=str(exc), status=409, form=form)
        except db.ValidationError as exc:
            return _render(selected_date, error=str(exc), status=400, form=form)
        return redirect(url_for("index", date=selected_date))

    @app.route("/bookings/<int:booking_id>/cancel", methods=["POST"])
    def cancel(booking_id):
        selected_date = _parse_date_arg(request.form.get("date"))
        try:
            db.cancel_booking(booking_id, app.config["DB_PATH"])
        except db.NotFoundError as exc:
            return _render(selected_date, error=str(exc), status=404)
        return redirect(url_for("index", date=selected_date))

    @app.route("/dashboard", methods=["GET"])
    def dashboard():
        path = app.config["DB_PATH"]
        rooms = db.list_rooms(path)
        today = date.today()
        default_start = (today - timedelta(days=DEFAULT_RANGE_DAYS - 1)).isoformat()
        default_end = today.isoformat()

        raw_start = request.args.get("start", "").strip()
        raw_end = request.args.get("end", "").strip()
        raw_room = request.args.get("room", "").strip()

        message = None
        status = 200

        def _try_parse(value):
            try:
                return datetime.strptime(value, "%Y-%m-%d").date()
            except (ValueError, TypeError):
                return None

        start = _try_parse(raw_start) if raw_start else None
        end = _try_parse(raw_end) if raw_end else None

        if raw_start and start is None:
            message = "Invalid start date; showing the default last 30 days."
            start = None
        if raw_end and end is None:
            message = "Invalid end date; showing the default last 30 days."
            end = None

        if start is None:
            start = today - timedelta(days=DEFAULT_RANGE_DAYS - 1)
        if end is None:
            end = today

        if end < start:
            start, end = end, start
            message = (message + " " if message else "") + (
                "Start date was after end date; the range was swapped."
            )

        room_id = None
        if raw_room:
            try:
                room_id = int(raw_room)
            except (TypeError, ValueError):
                room_id = None
            if room_id is not None and not any(r["id"] == room_id for r in rooms):
                room_id = None

        metrics = db.compute_dashboard_metrics(
            start.isoformat(), end.isoformat(), room_id=room_id, db_path=path
        )

        return (
            render_template(
                "dashboard.html",
                rooms=rooms,
                metrics=metrics,
                selected_start=start.isoformat(),
                selected_end=end.isoformat(),
                selected_room=room_id,
                message=message,
                default_range_days=DEFAULT_RANGE_DAYS,
            ),
            status,
        )

    return app


app = create_app()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=False)
