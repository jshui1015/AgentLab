# Student Society Reimbursements (offline, standard library only)

A small local web app for a student society to reimburse member expenses against a
fixed semester budget of **HKD 5,000**. It uses only the Python standard library
(`http.server`, `sqlite3`, `html`, `urllib.parse`, `argparse`) and stores every
record in a local SQLite file, so nothing is downloaded and no external service is
called. It works fully offline.

## Run

Requires Python 3.8+ (developed on Python 3.13). No packages to install.

```
python app.py
```

Then open <http://127.0.0.1:8000/> in a browser.

Optional flags:

```
python app.py --db path/to/reimbursement.db --host 127.0.0.1 --port 8000
```

The database defaults to `reimbursement.db` next to `app.py` (override with
`--db` or the `REIMBURSEMENT_DB` environment variable). The file is created and
seeded on first start; restarting the app reuses the same file, so all claims and
their statuses persist across restarts.

## Pages

| Page | Path | What it does |
| --- | --- | --- |
| Home | `/` | Links to both views and lists the mock members. |
| Member Claims | `/member` | Submit a claim (amount in HKD, category, expense date, short purpose) and see **My claims** with their status. |
| Treasurer Review | `/treasurer` | See **Remaining budget**, review **Waiting claims**, approve or reject them, mark approved claims as paid, and view approved/paid/rejected claims. |

## Rules enforced

1. A member submits a claim with an amount in HKD, a category, an expense date and
a short purpose, and sees the status of their own claims only.
2. A member may have at most **three** claims waiting for a decision; a fourth is
refused with a clear message.
3. The treasurer can approve or reject a waiting claim and mark an approved claim
as paid. A paid claim can never be approved or paid again.
4. If approving a claim would make approved plus paid claims exceed **HKD 5,000**,
the treasurer sees a budget warning and the approval is refused; the claim stays
waiting.

## Mock data

On first start the app seeds **clearly labelled mock data** for demonstration:

- Members: `Mock Member Alice (MOCK DATA)`, `Mock Member Ben (MOCK DATA)`,
  `Mock Member Cara (MOCK DATA)`.
- Six mock claims whose purposes start with `Mock claim:` (one paid, one approved,
  three waiting, one rejected).

Every seeded member and claim carries an `is_mock` flag and is shown with a
`MOCK DATA` badge in the pages. Claims submitted through the app are real records
(`is_mock = 0`) and are not labelled as mock.

## Tests

```
python -m unittest -v test_app.py
```

The suite covers each rule at the domain level and through the HTTP views. See
`EVIDENCE.md` for the rule-by-rule evidence.
