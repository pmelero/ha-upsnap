# Local test environment

A real Home Assistant (the version in the venv) with this integration and a fake
UpSnap server, to see the integration and the dashboard card working.

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt -r requirements_lint.txt
dev/run.sh
```

Then open <http://localhost:8123/upsnap-dev> and log in as `dev` / `dev`.

- `dev/config/custom_components/upsnap` links to the integration in this repository:
  restart Home Assistant after changing Python code. After changing the card, reload
  the page without cache (Ctrl+F5).
- `dev/fake_upsnap.py` serves four computers (Desktop, Laptop, NAS, Media PC) with
  different shutdown and Sleep-on-LAN settings. Power actions take 20 s
  (`--delay`), so the turning on/off and restarting states can be seen. Restart it
  to put the computers back in their first state.
- `dev/run.sh --reset` forgets users, entities and dashboards and sets everything up
  again.
