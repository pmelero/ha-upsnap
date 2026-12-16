"""Prepare the local Home Assistant in dev/config for trying the integration.

Runs the onboarding (user ``dev`` / ``dev``), adds the UpSnap integration
pointing at the fake server (dev/fake_upsnap.py) and saves a dashboard with the
UpSnap card at /upsnap-dev. Writes a long-lived token to dev/token.txt.

    python dev/bootstrap_ha.py [--ha http://localhost:8123] [--upsnap ...]
"""

from __future__ import annotations

import argparse
import asyncio
import itertools
from pathlib import Path

import aiohttp

USERNAME = PASSWORD = "dev"  # local throwaway instance
TOKEN_FILE = Path(__file__).parent / "token.txt"
DASHBOARD_PATH = "upsnap-dev"

DASHBOARD = {
    "title": "UpSnap",
    "views": [
        {
            "title": "Secciones",
            "path": "secciones",
            "type": "sections",
            "max_columns": 3,
            "sections": [
                {
                    "type": "grid",
                    "cards": [
                        {"type": "heading", "heading": "Todos los equipos"},
                        {"type": "custom:upsnap-card", "title": "Equipos"},
                    ],
                },
                {
                    "type": "grid",
                    "cards": [
                        {"type": "heading", "heading": "Elegidos y con confirmación"},
                        {
                            "type": "custom:upsnap-card",
                            "title": "Oficina",
                            "entities": ["switch.nas", "switch.desktop"],
                            "confirm_off": True,
                        },
                    ],
                },
                {
                    "type": "grid",
                    "cards": [
                        {"type": "heading", "heading": "Sin título"},
                        {"type": "custom:upsnap-card"},
                    ],
                },
            ],
        },
        {
            "title": "Masonry",
            "path": "masonry",
            "cards": [
                {"type": "custom:upsnap-card", "title": "Equipos"},
                {"type": "entities", "entities": ["switch.desktop", "switch.laptop"]},
            ],
        },
    ],
}


async def onboard(session: aiohttp.ClientSession, ha: str) -> str:
    """Create the owner, finish the onboarding and return an access token."""
    client_id = f"{ha}/"
    async with session.post(
        f"{ha}/api/onboarding/users",
        json={
            "client_id": client_id,
            "name": "Dev",
            "username": USERNAME,
            "password": PASSWORD,
            "language": "es",
        },
    ) as resp:
        resp.raise_for_status()
        auth_code = (await resp.json())["auth_code"]
    async with session.post(
        f"{ha}/auth/token",
        data={
            "grant_type": "authorization_code",
            "code": auth_code,
            "client_id": client_id,
        },
    ) as resp:
        resp.raise_for_status()
        token = (await resp.json())["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    for step, body in (
        ("core_config", {}),
        ("analytics", {}),
        (
            "integration",
            {"client_id": client_id, "redirect_uri": f"{ha}/?auth_callback=1"},
        ),
    ):
        async with session.post(
            f"{ha}/api/onboarding/{step}", json=body, headers=headers
        ) as resp:
            resp.raise_for_status()
    return token


async def add_upsnap(
    session: aiohttp.ClientSession, ha: str, token: str, upsnap: str
) -> None:
    """Add the UpSnap integration through its config flow."""
    headers = {"Authorization": f"Bearer {token}"}
    async with session.post(
        f"{ha}/api/config/config_entries/flow",
        json={"handler": "upsnap", "show_advanced_options": False},
        headers=headers,
    ) as resp:
        resp.raise_for_status()
        flow = await resp.json()
    async with session.post(
        f"{ha}/api/config/config_entries/flow/{flow['flow_id']}",
        json={
            "url": upsnap,
            "username": "homeassistant",
            "password": "upsnap",
            "verify_ssl": True,
        },
        headers=headers,
    ) as resp:
        resp.raise_for_status()
        result = await resp.json()
    if result.get("type") != "create_entry":
        raise RuntimeError(f"UpSnap config flow did not finish: {result}")
    print(f"UpSnap added: {result['title']}")


async def websocket_setup(
    session: aiohttp.ClientSession, ha: str, token: str, *, new_token: bool
) -> str | None:
    """Save the dashboard, set Spanish and optionally return a long-lived token."""
    ids = itertools.count(1)
    async with session.ws_connect(f"{ha.replace('http', 'ws', 1)}/api/websocket") as ws:
        await ws.receive_json()
        await ws.send_json({"type": "auth", "access_token": token})
        if (await ws.receive_json())["type"] != "auth_ok":
            raise RuntimeError("WebSocket authentication failed")

        async def call(message: dict) -> object:
            message_id = next(ids)
            await ws.send_json({"id": message_id, **message})
            while True:
                answer = await ws.receive_json()
                if answer.get("id") == message_id:
                    if not answer.get("success"):
                        raise RuntimeError(f"{message['type']}: {answer}")
                    return answer.get("result")

        dashboards = await call({"type": "lovelace/dashboards/list"})
        if not any(d["url_path"] == DASHBOARD_PATH for d in dashboards):
            await call(
                {
                    "type": "lovelace/dashboards/create",
                    "url_path": DASHBOARD_PATH,
                    "title": "UpSnap",
                    "icon": "mdi:desktop-tower-monitor",
                    "mode": "storage",
                    "require_admin": False,
                    "show_in_sidebar": True,
                }
            )
        await call(
            {
                "type": "lovelace/config/save",
                "url_path": DASHBOARD_PATH,
                "config": DASHBOARD,
            }
        )
        await call(
            {
                "type": "frontend/set_user_data",
                "key": "language",
                "value": {"language": "es", "number_format": "language"},
            }
        )
        if not new_token:
            return None
        return str(
            await call(
                {
                    "type": "auth/long_lived_access_token",
                    "client_name": "upsnap-dev",
                    "lifespan": 3650,
                }
            )
        )


async def main() -> None:
    """Run every step."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ha", default="http://localhost:8123")
    parser.add_argument("--upsnap", default="http://127.0.0.1:18090")
    parser.add_argument(
        "--dashboard-only",
        action="store_true",
        help="only save the dashboard again (uses dev/token.txt)",
    )
    args = parser.parse_args()
    async with aiohttp.ClientSession() as session:
        if args.dashboard_only:
            token = TOKEN_FILE.read_text().strip()
        else:
            token = await onboard(session, args.ha)
            await add_upsnap(session, args.ha, token, args.upsnap)
        long_lived = await websocket_setup(
            session, args.ha, token, new_token=not args.dashboard_only
        )
    if long_lived:
        TOKEN_FILE.write_text(long_lived)
    print(f"Ready: {args.ha}/{DASHBOARD_PATH} (user {USERNAME}, password {PASSWORD})")


if __name__ == "__main__":
    asyncio.run(main())
