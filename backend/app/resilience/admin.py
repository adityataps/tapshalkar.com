"""Owner-only circuit status/reset using local gateway credentials, never browser state."""

import argparse
import asyncio
import json
import httpx
from app.config import settings
from app.resilience.coordinator import RemoteCoordinator


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["status", "reset"])
    parser.add_argument("service", nargs="?")
    args = parser.parse_args()
    if not settings.gateway_url or not settings.gateway_shared_secret:
        parser.error(
            "Set GATEWAY_URL and GATEWAY_SHARED_SECRET locally; local-only state resets on backend restart."
        )
    if args.action == "reset" and not args.service:
        parser.error("reset requires the exact service name from status")
    async with httpx.AsyncClient() as client:
        result = await RemoteCoordinator(settings, client).call(
            args.action, {"service": args.service} if args.service else {}
        )
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
