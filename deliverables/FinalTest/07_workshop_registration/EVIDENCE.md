# Evidence that each rule works

All evidence comes from the automated test suite in `test_app.py`, which uses
only `unittest` from the Python standard library and drives the real
`WorkshopStore` and HTTP server from `app.py` against a temporary SQLite file.

## How to reproduce

```
python -m unittest -v test_app
```

## Recorded test run

The suite was run by the task's trusted runner against the delivered
`app.py` and `test_app.py`. Result: **10 tests, all OK** (exit status 0).

```
test_cancel_waiting_does_not_affect_confirmed (__main__.StoreTests) ... ok
test_duplicate_registration_rejected (__main__.StoreTests) ... ok
test_member_status_view (__main__.StoreTests) ... ok
test_organizer_list_and_check_in (__main__.StoreTests) ... ok
test_persistence_across_restart (__main__.StoreTests) ... ok
test_seed_three_sessions_one_full (__main__.StoreTests) ... ok
test_waiting_list_order_and_promotion (__main__.StoreTests) ... ok
test_pages_and_navigation (__main__.HttpTests) ... ok
test_http_register_cancel_checkin_flow (__main__.HttpTests) ... ok
test_imports_are_stdlib_only (__main__.StdlibOnlyTests) ... ok

Ran 10 tests in 1.156s

OK
```

## Rule-by-rule coverage

| # | Rule | Test(s) | What the test asserts |
| --- | --- | --- | --- |
| 1 | Three labelled mock sessions with limited capacity, one already full at startup | `StoreTests.test_seed_three_sessions_one_full`, `HttpTests.test_pages_and_navigation` | A fresh database has exactly 3 sessions, each with a title and capacity > 0; `Intro to Python` has capacity 3 and 3 confirmed members, so `available == 0` (full). The `/sessions` page shows `Capacity: 3` and `Available: 0`. |
| 2 | Member views sessions, registers, cancels, and sees confirmed / waiting-list status | `StoreTests.test_member_status_view`, `HttpTests.test_http_register_cancel_checkin_flow` | `list_sessions("Alice")` reports `confirmed` for session 1 and `not registered` for session 2; after registering, `Zoe` sees `waiting-list position 1` and `Yan` sees `waiting-list position 2`. The HTTP flow shows `confirmed` on `/sessions?member=Zoe` after promotion. |
| 3 | Duplicate registration for the same session is rejected with a clear message | `StoreTests.test_duplicate_registration_rejected`, `HttpTests.test_http_register_cancel_checkin_flow` | Registering `Alice` again (already confirmed) and registering `Zoe` twice (already waiting) both raise `RegistrationError` containing `already registered`. Over HTTP the second registration returns status 400 with `already registered` in the page. |
| 4 | Full session puts new registrations on the waiting list in order; cancelling a confirmed place promotes the earliest waiting member | `StoreTests.test_waiting_list_order_and_promotion`, `HttpTests.test_http_register_cancel_checkin_flow` | Registering `Zoe`, `Yan`, `Xia` on the full session returns `waiting` each time and the waiting list is `[Zoe, Yan, Xia]`. Cancelling `Alice` (confirmed) returns `promoted == "Zoe"`; confirmed count stays at capacity, waiting list becomes `[Yan, Xia]`, `Zoe` is `confirmed` and `Yan` is `waiting-list position 1`. Over HTTP the cancel page says `Zoe was promoted`. |
| 5 | Cancelling a waiting-list place removes the member without affecting confirmed places | `StoreTests.test_cancel_waiting_does_not_affect_confirmed` | Cancelling waiting member `Zoe` returns `cancelled_status == "waiting"` and `promoted is None`; the list of confirmed participants is identical before and after, and the waiting list becomes `[Yan]`. |
| 6 | Organizer sees each session's participant list with confirmed/waiting status and can check in confirmed participants | `StoreTests.test_organizer_list_and_check_in`, `HttpTests.test_pages_and_navigation`, `HttpTests.test_http_register_cancel_checkin_flow` | `participant_list` shows `Alice` as `confirmed` and `Zoe` as `waiting`; checking in `Alice` sets `checked_in == 1`; checking in waiting member `Zoe` or unknown `Nobody` raises `RegistrationError`. The `/organizer` page has heading `Organizer` and lists `Alice`; the HTTP check-in returns 200 with `Zoe checked in`. |
| 7 | All data persists in SQLite across application restarts | `StoreTests.test_persistence_across_restart` | After registering `Zoe` and `Yan`, cancelling `Alice` and checking in `Zoe`, a new `WorkshopStore` opened on the same database file still has 3 sessions, waiting list `[Yan]`, `Zoe` confirmed and checked in, and `Alice` absent. |
| 8 | Runs offline using only the Python standard library | `StdlibOnlyTests.test_imports_are_stdlib_only` | Parses `app.py` with `ast` and asserts every imported top-level module is in `sys.stdlib_module_names`; `urllib.request` is not imported by the application. |
| 9 | Run instructions and evidence covering each rule are included | `README.md`, this file | `README.md` gives the single start command, optional flags, seeded sessions and page descriptions; this file maps every rule to a passing test. |

## Notes

- The tests use temporary directories and an ephemeral port (`port=0`), so
  they do not touch the default `workshop.db` or require a fixed port.
- The HTTP tests start the real `ThreadingHTTPServer` from `app.py` and send
  real `GET`/`POST` requests with `urllib.request`; they check the HTTP status
  code and the returned HTML text.
- Browser rendering was not verified by a browser; the runtime validates the
  final package.
