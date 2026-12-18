# Workshop Registration (offline, standard library only)

A small local web application for the student society to run workshop
registrations without chat-message chaos. It uses only the Python standard
library and stores everything in a local SQLite file, so records survive
restarts. No internet connection, downloads or external services are needed.

## Requirements

- Python 3.13 (any Python 3.8+ with `sqlite3` should work)
- Nothing else: no pip installs, no third-party packages

## Run

From the folder containing `app.py`:

```
python app.py
```

The server starts at <http://127.0.0.1:8000/> and prints the URL and the
database path. Press `Ctrl+C` to stop it.

Optional flags:

```
python app.py --db my_workshops.db --host 127.0.0.1 --port 8080
```

- `--db` SQLite database file (default: `workshop.db` in the current folder;
  can also be set with the `WORKSHOP_DB` environment variable)
- `--host` interface to bind (default `127.0.0.1`, local only)
- `--port` port to listen on (default `8000`)

On first start with an empty database the app seeds three mock sessions:

| Session | Details | Capacity | At startup |
| --- | --- | --- | --- |
| Intro to Python | Monday 10:00-12:00, Room A | 3 | **Full** (Alice, Bob, Cara confirmed) |
| Public Speaking | Tuesday 14:00-16:00, Room B | 4 | 1 confirmed (Dan), 3 places free |
| Bike Repair Basics | Wednesday 09:00-11:00, Workshop | 2 | Empty, 2 places free |

## Pages

| Path | Page | What it does |
| --- | --- | --- |
| `/` | Home | Links to the two pages below |
| `/sessions` | **Sessions** | Members view the three sessions with capacity, confirmed count, places available and waiting-list size; enter their name to see their own status (confirmed, waiting-list position, or not registered); register or cancel. |
| `/organizer` | **Organizer** | Organizer views each session's participant list with confirmed/waiting status and checks confirmed participants in on the day. |

## How the rules behave

- **Register**: if a confirmed place is free the member becomes `confirmed`;
  if the session is full the member joins the waiting list in registration
  order and sees e.g. `waiting-list position 1`.
- **Duplicate registration**: registering the same name twice for the same
  session is rejected with a clear message (HTTP 400) and nothing changes.
- **Cancel a confirmed place**: the member is removed and the earliest
  waiting member is automatically promoted to `confirmed`; the page reports
  who was promoted.
- **Cancel a waiting-list place**: the member is removed from the waiting
  list; confirmed places are untouched and nobody is promoted.
- **Check-in**: only `confirmed` participants can be checked in; waiting-list
  members and unknown names are rejected with a message.
- **Persistence**: every change is written to the SQLite file immediately, so
  stopping and restarting `python app.py` (with the same `--db`) keeps all
  sessions, registrations, waiting order and check-in flags.

## Tests

The test suite uses only `unittest` from the standard library:

```
python -m unittest -v test_app
```

See `EVIDENCE.md` for how each rule is covered and the recorded test results.
