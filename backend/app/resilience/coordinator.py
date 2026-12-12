"""Operational state only: local development or authenticated durable gateway RPC."""

import asyncio
import json
import time
from datetime import datetime, timezone
from uuid import uuid4

import httpx

from app.resilience.auth import sign


class Rejected(Exception):
    def __init__(self, code="temporarily_unavailable", retry_after=60, service=None):
        self.code, self.retry_after, self.service = code, retry_after, service
        super().__init__(code)


class LocalCoordinator:
    def __init__(self, settings, clock=time.time):
        self.cfg, self.clock = settings, clock
        self.lock = asyncio.Lock()
        self.windows, self.leases, self.reservations, self.services = {}, {}, {}, {}

    async def call(self, action, data):
        async with self.lock:
            now, cfg = self.clock(), self.cfg
            self.windows = {k: v for k, v in self.windows.items() if v["until"] > now}
            self.leases = {k: v for k, v in self.leases.items() if v["until"] > now}
            self.reservations = {
                k: v for k, v in self.reservations.items() if v["until"] > now
            }
            if action == "admit":
                kind, ip, visitor = data["kind"], data["ip"], data["visitor"]
                checks = (
                    [(f"contact:{ip}", 3600, cfg.contact_requests_per_hour)]
                    if kind == "contact"
                    else [
                        (f"ip:{ip}", 60, cfg.chat_requests_per_minute),
                        (f"visitor:{visitor}", 3600, cfg.browser_requests_per_hour),
                    ]
                )
                for key, seconds, limit in checks:
                    window = self.windows.get(key)
                    if window and window["value"] >= limit:
                        raise Rejected(
                            "rate_limited", max(1, int(window["until"] - now))
                        )
                if kind == "chat" and (
                    len(self.leases) >= cfg.chat_global_concurrency
                    or sum(v["visitor"] == visitor for v in self.leases.values())
                    >= cfg.browser_concurrency
                ):
                    raise Rejected("busy", 5)
                for key, seconds, limit in checks:
                    window = self.windows.setdefault(
                        key, {"value": 0, "until": now + seconds}
                    )
                    window["value"] += 1
                if kind == "contact":
                    return {"allowed": True}
                lease = str(uuid4())
                self.leases[lease] = {
                    "visitor": visitor,
                    "until": now + cfg.run_timeout_seconds + 30,
                    "claimed": False,
                }
                return {"lease_id": lease}
            if action == "claim":
                lease = self.leases.get(data["lease_id"])
                if not lease or lease["claimed"]:
                    raise Rejected("invalid_admission", 1)
                lease["claimed"] = True
                return {
                    "allowed": True,
                    "remaining_seconds": max(0, int(lease["until"] - now - 30)),
                }
            if action == "release":
                self.leases.pop(data["lease_id"], None)
                return {"released": True}
            if action == "reserve":
                if data["lease_id"] not in self.leases:
                    raise Rejected("invalid_admission", 1)
                date = datetime.fromtimestamp(now, timezone.utc)
                keys = [f"day:{date:%Y-%m-%d}", f"month:{date:%Y-%m}"]
                amount = int(data["amount"])
                if amount < 0:
                    raise ValueError("Negative reservation")
                for key, limit in zip(
                    keys, [cfg.budget_daily_usd, cfg.budget_monthly_usd]
                ):
                    if (
                        limit
                        and self.windows.get(key, {}).get("value", 0) + amount
                        > limit * 1_000_000
                    ):
                        raise Rejected("budget_exhausted", 3600)
                for key in keys:
                    window = self.windows.setdefault(
                        key, {"value": 0, "until": now + 32 * 86400}
                    )
                    window["value"] += amount
                reservation = str(uuid4())
                self.reservations[reservation] = {
                    "amount": amount,
                    "keys": keys,
                    "until": now + 32 * 86400,
                }
                return {"reservation_id": reservation}
            if action == "settle":
                reservation = self.reservations.pop(data["reservation_id"], None)
                if reservation and data.get("actual") is not None:
                    difference = max(0, int(data["actual"])) - reservation["amount"]
                    for key in reservation["keys"]:
                        if key in self.windows:
                            self.windows[key]["value"] += difference
                return {"settled": True}
            if action == "status":
                return {"services": list(self.services.values())}
            service = data["service"]
            current = self.services.setdefault(
                service,
                {
                    "service": service,
                    "state": "unknown",
                    "failures": 0,
                    "retry_at": 0,
                    "probe_until": 0,
                },
            )
            if action == "reset":
                self.services.pop(service, None)
                return {"reset": True}
            if action == "check":
                if (
                    current["state"] == "reconnect_required"
                    or current["retry_at"] > now
                    or current["probe_until"] > now
                ):
                    raise Rejected(
                        current.get("code", "temporarily_unavailable"),
                        max(
                            1,
                            int(max(current["retry_at"], current["probe_until"]) - now),
                        ),
                        service,
                    )
                if current["state"] == "unavailable":
                    current["probe_until"] = now + cfg.run_timeout_seconds
                return {
                    "allowed": True,
                    "probe": current["state"] in {"unavailable", "degraded"},
                }
            if action != "report":
                raise ValueError("Unknown action")
            previous = current["state"]
            failure = data.get("failure")
            if failure:
                current["failures"] += 1
                code = failure["code"]
                current["code"] = code
                immediate = code in {
                    "rate_limited",
                    "billing_unavailable",
                    "reconnect_required",
                    "configuration_error",
                }
                opened = (
                    immediate
                    or current["failures"] >= cfg.circuit_failure_threshold
                    or previous == "unavailable"
                )
                current["state"] = (
                    "reconnect_required"
                    if code == "reconnect_required"
                    else "unavailable"
                    if opened
                    else "degraded"
                )
                cooldown = (
                    cfg.billing_cooldown_seconds
                    if code in {"billing_unavailable", "configuration_error"}
                    else min(
                        cfg.circuit_max_cooldown_seconds,
                        cfg.circuit_cooldown_seconds
                        * 2
                        ** min(
                            10,
                            max(0, current["failures"] - cfg.circuit_failure_threshold),
                        ),
                    )
                )
                current["retry_at"] = (
                    now + max(cooldown, failure.get("retry_after") or 0)
                    if opened
                    else 0
                )
            else:
                current.update(state="healthy", failures=0, retry_at=0)
                current.pop("code", None)
            current["probe_until"] = 0
            current["updated_at"] = now
            transition = (
                "opened"
                if previous not in {"unavailable", "reconnect_required"}
                and current["state"] in {"unavailable", "reconnect_required"}
                else "recovered"
                if previous in {"unavailable", "reconnect_required"} and not failure
                else ""
            )
            return {"service": dict(current), "transition": transition}


class RemoteCoordinator:
    def __init__(self, settings, client):
        self.settings, self.client = settings, client

    async def call(self, action, data):
        path = f"/internal/{action}"
        body = json.dumps(data, separators=(",", ":")).encode()
        headers = sign(self.settings.gateway_shared_secret, "POST", path, body)
        headers["Content-Type"] = "application/json"
        try:
            response = await self.client.post(
                f"{self.settings.gateway_url.rstrip('/')}{path}",
                content=body,
                headers=headers,
                timeout=5,
            )
            if response.status_code in {429, 503, 403}:
                error = response.json()
                raise Rejected(
                    error.get("code", "temporarily_unavailable"),
                    error.get("retry_after", 60),
                    error.get("service"),
                )
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as error:
            raise Rejected("temporarily_unavailable", 30, "Coordinator") from error


def create_coordinator(settings, client):
    if settings.gateway_required and not (
        settings.gateway_url and settings.gateway_shared_secret
    ):
        raise ValueError("Production gateway URL and shared secret are required")
    return (
        RemoteCoordinator(settings, client)
        if settings.gateway_url
        else LocalCoordinator(settings)
    )
