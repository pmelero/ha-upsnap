"""A fake UpSnap server for trying the integration and the card locally.

It implements the part of UpSnap's API (PocketBase) the integration uses: login,
the devices and permissions collections, and the power actions. Power actions
go through ``pending`` like in UpSnap and settle after a few seconds, so the
"turning on/off" and "restarting" states can be seen in Home Assistant.

    python dev/fake_upsnap.py [--port 18090] [--delay 20]

Log in with any username and the password ``upsnap``.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import logging
import time

from aiohttp import web

PASSWORD = "upsnap"
USER_ID = "hauser000000001"

DEVICES: dict[str, dict] = {
    "desktop00000001": {
        "name": "Desktop",
        "ip": "192.168.1.20",
        "mac": "aa:bb:cc:00:00:01",
        "status": "online",
        "sol_enabled": True,
        "shutdown_cmd": "net rpc shutdown ...",
    },
    "laptop000000002": {
        "name": "Laptop",
        "ip": "192.168.1.21",
        "mac": "aa:bb:cc:00:00:02",
        "status": "offline",
        "sol_enabled": False,
        "shutdown_cmd": "ssh laptop poweroff",
    },
    "nas000000000003": {
        "name": "NAS",
        "ip": "192.168.1.22",
        "mac": "aa:bb:cc:00:00:03",
        "status": "online",
        "sol_enabled": False,
        "shutdown_cmd": "ssh nas poweroff",
    },
    "mediapc00000004": {
        "name": "Media PC",
        "ip": "192.168.1.23",
        "mac": "aa:bb:cc:00:00:04",
        "status": "offline",
        "sol_enabled": True,
        "shutdown_cmd": "",
    },
}

_LOGGER = logging.getLogger("fake_upsnap")


def _token() -> str:
    def part(data: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")

    return f"{part({'alg': 'none'})}.{part({'exp': int(time.time()) + 86400})}.sig"


TOKEN = _token()


def _fields(record_id: str, device: dict, fields: str | None) -> dict:
    record = {"id": record_id, **{k: v for k, v in device.items()}}
    if fields:
        wanted = set(fields.split(","))
        record = {k: v for k, v in record.items() if k in wanted}
    return record


def _authorized(request: web.Request) -> bool:
    return request.headers.get("Authorization", "").removeprefix("Bearer ") == TOKEN


async def auth(request: web.Request) -> web.Response:
    """Log in (POST /api/collections/<collection>/auth-with-password)."""
    body = await request.json()
    if request.match_info["collection"] != "users" or body.get("password") != PASSWORD:
        return web.json_response({"message": "Failed to authenticate."}, status=400)
    return web.json_response(
        {"token": TOKEN, "record": {"id": USER_ID, "username": body.get("identity")}}
    )


async def records(request: web.Request) -> web.Response:
    """List the devices or permissions collection."""
    if not _authorized(request):
        # PocketBase lists nothing (instead of failing) without a valid token.
        return web.json_response({"page": 1, "totalPages": 0, "items": []})
    collection = request.match_info["collection"]
    if collection == "devices":
        items = [
            _fields(device_id, device, request.query.get("fields"))
            for device_id, device in sorted(
                DEVICES.items(), key=lambda item: item[1]["name"]
            )
            if 'shutdown_cmd != ""' not in request.query.get("filter", "")
            or device["shutdown_cmd"]
        ]
    elif collection == "permissions":
        items = [{"power": list(DEVICES)}]
    else:
        return web.json_response({"message": "Not found."}, status=404)
    return web.json_response(
        {
            "page": 1,
            "perPage": 200,
            "totalPages": 1,
            "totalItems": len(items),
            "items": items,
        }
    )


async def _settle(device: dict, steps: list[tuple[float, str]]) -> None:
    for delay, status in steps:
        await asyncio.sleep(delay)
        device["status"] = status
        _LOGGER.info("%s is now %s", device["name"], status)


async def power(request: web.Request) -> web.Response:
    """Start a power action (GET /api/upsnap/<action>/<device id>)."""
    if not _authorized(request):
        return web.json_response({"message": "Unauthorized."}, status=401)
    action = request.match_info["action"]
    device = DEVICES.get(request.match_info["device_id"])
    if device is None:
        return web.json_response({"message": "Not found."}, status=404)
    delay: float = request.app["delay"]
    _LOGGER.info("%s %s", action, device["name"])
    device["status"] = "pending"
    if action == "wake":
        steps = [(delay, "online")]
    elif action in ("shutdown", "sleep"):
        steps = [(delay, "offline")]
    elif action == "reboot":
        steps = [(delay / 2, "offline"), (1, "pending"), (delay / 2, "online")]
    else:
        return web.json_response({"message": "Unknown action."}, status=400)
    request.app["tasks"].add(asyncio.create_task(_settle(device, steps)))
    return web.json_response({"id": request.match_info["device_id"], **device})


def main() -> None:
    """Run the fake server."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=18090)
    parser.add_argument("--delay", type=float, default=20, help="seconds per action")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    app = web.Application()
    app["delay"] = args.delay
    app["tasks"] = set()
    app.router.add_post("/api/collections/{collection}/auth-with-password", auth)
    app.router.add_get("/api/collections/{collection}/records", records)
    app.router.add_get("/api/upsnap/{action}/{device_id}", power)
    web.run_app(app, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
