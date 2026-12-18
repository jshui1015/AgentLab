# Rule-by-Rule Evidence

All evidence below comes from the automated `unittest` suite in `test_app.py`, which exercises the real `LendingService` (SQLite) and the real HTTP handler in `app.py`. Run it with:

```bash
python -m unittest -v test_app.py
```

Last recorded run: **20 tests, all OK** (Python 3.13, no network, standard library only).

## Rule 1 — Members see available items and borrow for seven days

- `TestBorrowing.test_available_items_visible_and_seven_day_loan`: `available_items()` contains `CAM-001`; borrowing it on 2026-01-10 produces `due_on == 2026-01-17` (exactly `LOAN_DAYS = 7` days later), the item status becomes `on_loan`, and it disappears from `available_items()`.
- `TestBorrowing.test_cannot_borrow_item_already_on_loan`: a second member cannot borrow an item that is already on loan.
- `TestBorrowing.test_unknown_item_rejected` and `test_member_name_required`: unknown items and blank member names are rejected with `LendingError`.
- `TestWebInterface.test_homepage_headings_and_navigation`: `GET /` returns 200 and contains the headings `Equipment Lending`, `Available Items`, `Outstanding Loans`, navigation links, and the seeded item `CAM-001`.

## Rule 2 — A member may hold at most two items

- `TestBorrowing.test_third_item_rejected`: after Alice borrows `CAM-001` and `MIC-001`, borrowing `PRO-001` raises `LendingError` containing `limit`; Alice still holds exactly `MAX_ITEMS_PER_MEMBER = 2` loans and `PRO-001` stays `available`.
- `TestBorrowing.test_limit_frees_up_after_return`: returning one item lets Alice borrow `PRO-001`.
- `TestBorrowing.test_other_member_unaffected_by_limit`: Bob can still borrow while Alice holds two items.
- `TestWebInterface.test_borrow_third_rejected_and_return_flow`: over HTTP, the third borrow returns the page with `limit is 2` and `PRO-001` still listed as available.

## Rule 3 — Manager lists outstanding and overdue loans and records returns

- `TestManagerActions.test_outstanding_and_overdue_listing`: with one loan borrowed 10 days ago and one borrowed today, `outstanding_loans()` returns both, while `overdue_loans(today)` returns only the older one; `is_overdue` is `True` for the old loan and `False` for the fresh one.
- `TestManagerActions.test_record_return_closes_loan`: `return_item` sets `returned_on`, removes the loan from `outstanding_loans()`, restores the item to `available`, and a second return of the same loan is rejected.
- `TestManagerActions.test_return_unknown_loan_rejected`: returning a non-existent loan raises `LendingError`.
- `TestWebInterface.test_borrow_third_rejected_and_return_flow`: posting to `/return` with a real loan id returns the page with `Recorded return`.

## Rule 4 — Manager marks maintenance; maintenance items cannot be borrowed

- `TestManagerActions.test_maintenance_blocks_borrowing`: `mark_maintenance("PRO-001")` sets status `maintenance`, removes it from `available_items()`, and `borrow("Alice", "PRO-001")` raises `LendingError` mentioning `maintenance`; the status stays `maintenance`.
- `TestManagerActions.test_cannot_mark_on_loan_item_maintenance`: an item currently on loan cannot be marked under maintenance.
- `TestManagerActions.test_clear_maintenance_restores_availability`: `clear_maintenance` returns the item to `available` and it can then be borrowed.
- `TestWebInterface.test_maintenance_flow_over_http`: posting to `/maintenance` shows `under maintenance`; a subsequent `/borrow` for that item shows `cannot be borrowed`.

## Supporting checks

- **Offline / standard library only** — `TestOfflineAndSeed.test_only_standard_library_imports` parses `app.py` and `lending.py` and asserts every import is in `sys.stdlib_module_names` or is a local module (`app`, `lending`).
- **Seeded inventory** — `TestOfflineAndSeed.test_seed_inventory`: exactly 10 items, unique IDs, each with a non-empty category and label and a valid status; all 10 start `available`. The seed list is `CAM-001`, `CAM-002`, `MIC-001`, `MIC-002`, `PRO-001`, `PRO-002`, `LGT-001`, `TRP-001`, `SPK-001`, `CBL-001`.
- **Persistence across restart** — `TestPersistence.test_loans_returns_and_maintenance_survive_restart`: after closing and reopening the same SQLite file, the open loan is still outstanding, the returned item is `available`, the maintenance item is still `maintenance` and still cannot be borrowed, and the returned loan is no longer outstanding. `TestOfflineAndSeed.test_seed_not_duplicated_after_restart` confirms the seed is not re-inserted on restart.

## Notes

- The HTTP checks above use Python's `urllib` against a server started in-process on port 0; no browser automation was run.
- Overdue status is computed from the loan's `due_on` date versus today's date, so the overdue listing is date-dependent by design.