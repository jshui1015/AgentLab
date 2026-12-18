# Rule-by-rule evidence

All evidence below comes from the delivered test suite `test_app.py`, which
exercises the domain logic in `lending.py` and the HTTP views in `app.py`.

Run the suite with:

```
python -m unittest -v test_app.py
```

## Rule 1 - submit a claim and see own claims with status

- `DomainRuleTests.test_rule1_submit_and_list_own_claims`: submits a claim for
  member `M1` with amount, category, expense date and purpose; asserts the new
  claim is stored with status `waiting`, appears in `M1`'s claim list, and does
  not appear in `M2`'s list.
- `DomainRuleTests.test_rule1_validation`: rejects zero/negative/decimal/non-numeric
  amounts, unknown categories, invalid dates and blank purposes.
- `HttpViewTests.test_home_and_views_render`: `GET /member?member_id=M1` returns
  200 and shows `Member Claims`, `Submit a claim`, `My claims`, and only `M1`'s
  claims (not `M2`'s).
- `HttpViewTests.test_http_submit_and_cap`: `POST /member/claim` returns 200 with
  the message `submitted and is waiting`.

## Rule 2 - at most three waiting claims per member

- `DomainRuleTests.test_rule2_three_waiting_allowed_fourth_refused`: three waiting
  claims for `M1` are accepted; the fourth raises `RuleError` containing
  `maximum is 3`; the waiting count stays at 3; another member is unaffected.
- `HttpViewTests.test_http_submit_and_cap`: three `POST /member/claim` requests
  return 200; the fourth returns 400 with `maximum is 3` in the page.

## Rule 3 - approve, reject, mark paid; paid claims are immutable

- `DomainRuleTests.test_rule3_approve_reject_pay_and_paid_immutable`: a waiting
  claim is approved, then marked paid; a second approve and a second pay both
  raise `RuleError` containing `already paid` and the status stays `paid`; a
  rejected claim cannot be approved or paid.
- `HttpViewTests.test_http_budget_warning_and_paid_lock`: after approve and pay
  via `POST /treasurer/action`, a repeat `pay` and a repeat `approve` both return
  400 with `already paid`.

## Rule 4 - budget overflow warns and blocks approval

- `DomainRuleTests.test_rule4_budget_overflow_blocks_approval`: with HKD 2,000
  already committed (HKD 3,000 remaining), approving a HKD 3,001 claim raises
  `RuleError` containing `Budget warning` and `5000`, and the claim stays
  `waiting`; a HKD 3,000 claim is approved and remaining becomes 0; a further
  HKD 1 claim is then blocked and stays waiting.
- `HttpViewTests.test_http_budget_warning_and_paid_lock`: approving a HKD 3,500
  claim via `POST /treasurer/action` returns 400 with `Budget warning` in the
  page and the claim remains `waiting`.
- `DomainRuleTests.test_budget_summary_initial`: the fixed budget is HKD 5,000
  and the treasurer view shows `Remaining budget` (checked in
  `HttpViewTests.test_home_and_views_render`, which expects `HKD 3000`).

## Persistence across restart

- `DomainRuleTests.test_persistence_across_reconnect`: a submitted and approved
  claim is still present with the same status when the database is reopened, and
  re-running `init_db` does not duplicate the seed data.
- `HttpViewTests.test_http_persistence_across_restart`: a claim submitted over
  HTTP is still shown after the server is shut down and a new server is started
  on the same database file.

## Mock data labelling

- `DomainRuleTests.test_seed_data_is_mock_and_labelled`: all three seeded members
  have `is_mock = 1` and `MOCK DATA` in their name; all six seeded claims have
  `is_mock = 1` and `Mock claim` in their purpose.
- `HttpViewTests.test_home_and_views_render`: the home page and member page
  contain `MOCK DATA`.

## Offline / standard library only

`app.py` imports only `argparse`, `html`, `os`, `sys`, `http.server`,
`urllib.error`, `urllib.parse`, `urllib.request` and the local `lending` module;
`lending.py` imports only `os`, `sqlite3` and `datetime`. No third-party package
is used and no external service is contacted.

## Test run status

The suite was executed by the trusted runner during development and reported
`Ran 12 tests ... OK` (see the task run record). Re-run the command above to
confirm on your machine.
