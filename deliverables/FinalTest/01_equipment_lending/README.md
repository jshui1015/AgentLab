# Equipment Lending

A small offline equipment lending application for a student society. It uses only the Python standard library and stores all data in a local SQLite file.

## Requirements

- Python 3.10 or newer (developed and tested on Python 3.13)
- No internet connection, no third-party packages, no external services

## Run the application

From the project directory:

```bash
python app.py
```

Then open <http://127.0.0.1:8000/> in a browser. The page is titled **Equipment Lending** and has three sections: **Available Items**, **Outstanding Loans**, and **Inventory**.

Optional flags:

```bash
python app.py --db /path/to/lending.db --host 127.0.0.1 --port 8000
```

The database defaults to `lending.db` next to `app.py`; the `LENDING_DB` environment variable is also honoured. On first start the database is created and seeded with ten mock items. Stop the server with `Ctrl+C`; all loans, returns, and maintenance flags remain in the database file and are reloaded on the next start.

## Using the application

- **Member:** the *Available Items* table lists every item with status `available`. Enter a member name and press *Borrow for 7 days*. The item moves to *Outstanding Loans* with a due date seven days later. A member may hold at most two items; a third attempt is rejected with a message such as `Alice already holds 2 items; the limit is 2.`
- **Manager:** the *Outstanding Loans* table lists every open loan, marks overdue loans in red, and offers *Record return* for each. The *Inventory* table lists all items with their status and offers *Mark under maintenance* / *Return to service*. Items under maintenance are not listed as available and cannot be borrowed.

## Run the tests

```bash
python -m unittest -v test_app.py
```

The suite uses only `unittest` and the standard library. It covers the offline/standard-library check, the seeded inventory, the seven-day loan, the two-item limit, outstanding and overdue listings, returns, maintenance, persistence across a simulated restart, and the HTTP interface.

## Files

| File | Purpose |
| --- | --- |
| `lending.py` | SQLite-backed lending rules (borrow, return, maintenance, reporting) |
| `app.py` | Local HTTP server and HTML page (`/`) |
| `test_app.py` | `unittest` suite covering every rule |
| `EVIDENCE.md` | Rule-by-rule evidence that each rule works |

See `EVIDENCE.md` for the rule-by-rule evidence.