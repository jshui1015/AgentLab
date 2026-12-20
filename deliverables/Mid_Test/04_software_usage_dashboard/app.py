"""Meeting Room Booking - Flask app backed by a single SQLite database."""

import datetime
import os

from flask import Flask, flash, redirect, render_template, request, url_for

import models


def create_app(data_path=None):
    app = Flask(__name__)
    app.secret_key = os.environ.get("SECRET_KEY", "meeting-room-booking-dev-key")
    app.config["DB_PATH"] = data_path or models.db_path()
    models.init_db(app.config["DB_PATH"])

    def dbp():
        return app.config["DB_PATH"]

    def today():
        return datetime.date.today().isoformat()

    def parse_date(value):
        try:
            return datetime.date.fromisoformat(value).isoformat()
        except (TypeError, ValueError):
            return None

    def slot_options():
        return [{"index": i, "label": models.SLOT_LABELS[i]} for i in range(models.SLOT_COUNT + 1)]

    @app.context_processor
    def inject_globals():
        return {"rooms": models.list_rooms(dbp()), "today": today()}

    @app.route("/")
    def index():
        date = parse_date(request.args.get("date", "")) or today()
        room_list = models.list_rooms(dbp())
        bookings = models.bookings_for_date(date, path=dbp())
        grid = []
        for room in room_list:
            cells = []
            for i in range(models.SLOT_COUNT):
                owner = None
                for b in bookings:
                    if b["room_id"] == room["id"] and b["start_slot"] <= i < b["end_slot"]:
                        owner = b["booker"]
                        break
                cells.append({"index": i, "label": models.SLOT_LABELS[i], "booker": owner})
            grid.append({"room": room, "cells": cells})
        return render_template("index.html", date=date, grid=grid)

    @app.route("/book", methods=["GET", "POST"])
    def book():
        form = {
            "room": request.form.get("room", ""),
            "date": request.form.get("date", "") or today(),
            "start": request.form.get("start", ""),
            "end": request.form.get("end", ""),
            "name": request.form.get("name", ""),
        }
        if request.method == "POST":
            errors = []
            room = models.room_by_name(form["room"], dbp())
            if not room:
                errors.append("Please choose a valid room.")
            date = parse_date(form["date"])
            if not date:
                errors.append("Please enter a valid date (YYYY-MM-DD).")
            try:
                start = int(form["start"])
                end = int(form["end"])
            except (TypeError, ValueError):
                start = end = None
                errors.append("Please choose a valid start and end slot.")
            if start is not None and end is not None:
                if not (0 <= start < models.SLOT_COUNT and 0 < end <= models.SLOT_COUNT):
                    errors.append("Slots must be within 08:00-18:00.")
                elif end <= start:
                    errors.append("End time must be after start time.")
            name = form["name"].strip()
            if not name:
                errors.append("Your name is required.")
            if not errors:
                booking_id, error = models.create_booking(room["id"], date, start, end, name, path=dbp())
                if error:
                    errors.append(error)
                else:
                    flash("Booking confirmed: %s on %s, %s-%s for %s." % (
                        room["name"], date, models.SLOT_LABELS[start], models.SLOT_LABELS[end], name), "success")
                    return redirect(url_for("bookings"))
            for e in errors:
                flash(e, "error")
        return render_template("book.html", form=form, slots=slot_options())

    @app.route("/bookings")
    def bookings():
        date = parse_date(request.args.get("date", ""))
        room_name = request.args.get("room", "")
        room = models.room_by_name(room_name, dbp()) if room_name else None
        items = models.upcoming_bookings(date=date, room_id=room["id"] if room else None, path=dbp())
        for b in items:
            b["start_label"] = models.SLOT_LABELS[b["start_slot"]]
            b["end_label"] = models.SLOT_LABELS[b["end_slot"]]
        return render_template("bookings.html", items=items, date=date or "", room=room_name)

    @app.route("/bookings/<int:booking_id>/cancel", methods=["GET", "POST"])
    def cancel(booking_id):
        booking = models.get_booking(booking_id, dbp())
        if not booking:
            flash("That booking no longer exists.", "error")
            return redirect(url_for("bookings"))
        booking["start_label"] = models.SLOT_LABELS[booking["start_slot"]]
        booking["end_label"] = models.SLOT_LABELS[booking["end_slot"]]
        if request.method == "POST":
            if request.form.get("confirm") == "yes":
                models.cancel_booking(booking_id, dbp())
                flash("Booking cancelled. The slot is now free.", "success")
            else:
                flash("Cancellation was not confirmed.", "error")
            return redirect(url_for("bookings"))
        return render_template("bookings.html", items=[], date="", room="",
                               pending_cancel=booking)

    @app.route("/dashboard")
    def dashboard():
        default_end = datetime.date.today()
        default_start = default_end - datetime.timedelta(days=29)
        raw_start = request.args.get("start", "")
        raw_end = request.args.get("end", "")
        start = parse_date(raw_start) if raw_start else default_start.isoformat()
        end = parse_date(raw_end) if raw_end else default_end.isoformat()
        error = None
        if raw_start and not start:
            error = "Please enter a valid start date (YYYY-MM-DD)."
        elif raw_end and not end:
            error = "Please enter a valid end date (YYYY-MM-DD)."
        elif start and end and start > end:
            error = "The start date must be on or before the end date."
        if error:
            start = default_start.isoformat()
            end = default_end.isoformat()
            metrics = models.dashboard_metrics(start, end, path=dbp())
            return render_template("dashboard.html", metrics=metrics, start=start, end=end,
                                   error=error), 200
        metrics = models.dashboard_metrics(start, end, path=dbp())
        return render_template("dashboard.html", metrics=metrics, start=start, end=end, error=None)

    @app.route("/help")
    def help_page():
        return render_template("help.html")

    return app


if __name__ == "__main__":
    app = create_app()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=False)
