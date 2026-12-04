# Workshop registration application — repaired delivery

This is a separate repair of run `a1dc54293db246d88d631273e5da09dc`; the original failed run remains unchanged.

Requires Python 3.13 (validated in Docker). No third-party packages are needed.

```powershell
python app.py
```

Open http://127.0.0.1:8000/ for sessions and registration, or http://127.0.0.1:8000/organizer for participant lists and check-in. The database defaults to `workshops.db` alongside the application; `WORKSHOP_DB` can select another location and `PORT` can change the port. Stop with Ctrl+C.

The repaired delivery adds `templates/error.html`, using escaped messages. Duplicate registration, invalid check-in and missing registration errors now return HTTP 400 instead of failing while loading an absent error page.

```powershell
python test_rules.py
python test_error_paths.py
```

All 13 original regression tests and five additional independent checks passed in network-disabled Docker. Independent checks include error responses, HTML escaping and the presence of all statically referenced render templates. Test logs are included. This is a local demonstration application; authentication and public deployment were not assessed.
