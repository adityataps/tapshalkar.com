"""Safe provider failures, shared circuit recovery and deduplicated owner alerts."""

import asyncio
import random
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx

from app.resilience.coordinator import Rejected
from app.tools.cache import CACHE_OFFLINE, CACHE_FORCE_REFRESH

MESSAGES = {
    "empty_response": "The AI couldn't produce an answer this time. Please try again.",
    "temporarily_unavailable": "This service is temporarily unavailable.",
    "rate_limited": "This service is cooling down after a rate limit.",
    "billing_unavailable": "This service is temporarily unavailable.",
    "reconnect_required": "This integration needs to be reconnected by the site owner.",
    "configuration_error": "This service is being configured.",
    "budget_exhausted": "The chat usage allowance has been reached. Please try again later.",
    "busy": "Chat is busy. Please try again shortly.",
    "invalid_request": "This tool could not use those arguments.",
    "invalid_admission": "Please reload and try again.",
}


@dataclass
class ProviderFailure(Exception):
    service: str
    code: str = "temporarily_unavailable"
    retryable: bool = False
    retry_after: int | None = None

    def public(self):
        return {
            "service": self.service,
            "code": self.code,
            "retryable": self.retryable,
            "retry_after": self.retry_after,
            "message": MESSAGES.get(self.code, MESSAGES["temporarily_unavailable"]),
        }


def classify(error, service):
    if isinstance(error, ProviderFailure):
        return error
    if isinstance(error, Rejected):
        return ProviderFailure(
            error.service or service, error.code, False, error.retry_after
        )
    visited = set()
    while id(error) not in visited:
        visited.add(id(error))
        if (
            getattr(error, "status_code", None)
            or isinstance(getattr(error, "code", None), int)
            or getattr(error, "response", None) is not None
        ):
            break
        chained = error.__cause__ or error.__context__
        if chained is None:
            break
        error = chained
    response = getattr(error, "response", None)
    status = getattr(error, "status_code", None) or getattr(
        response, "status_code", None
    )
    if status is None and isinstance(getattr(error, "code", None), int):
        status = error.code
    body = getattr(error, "body", None) or getattr(error, "response_json", None)
    if body is None and response is not None:
        try:
            body = response.json()
        except (ValueError, AttributeError):
            pass
    detail = str(body or "").lower()
    retry_after = None
    if response is not None:
        raw = response.headers.get("retry-after")
        if raw:
            try:
                retry_after = min(604800, max(1, int(float(raw))))
            except ValueError:
                try:
                    retry_after = min(
                        604800,
                        max(
                            1, int(parsedate_to_datetime(raw).timestamp() - time.time())
                        ),
                    )
                except (ValueError, TypeError, OverflowError):
                    pass
    if status == 402 or any(
        word in detail
        for word in [
            "credit balance",
            "insufficient_quota",
            "enforced_spend_limit_reached",
            "billing_error",
        ]
    ):
        return ProviderFailure(service, "billing_unavailable", False, retry_after)
    if status == 401 or "invalid_grant" in detail:
        return ProviderFailure(service, "reconnect_required", False)
    if status == 429 or (
        status == 403
        and response is not None
        and response.headers.get("x-ratelimit-remaining") == "0"
    ):
        return ProviderFailure(service, "rate_limited", False, retry_after or 60)
    if status in {400, 403, 404}:
        return ProviderFailure(service, "configuration_error", False)
    retryable = (
        status in {408, 409}
        or status is not None
        and status >= 500
        or isinstance(error, (TimeoutError, httpx.TransportError))
        or type(error).__name__
        in {
            "APIConnectionError",
            "APITimeoutError",
            "ServiceUnavailable",
            "ResourceExhausted",
        }
    )
    return ProviderFailure(
        service, "temporarily_unavailable", bool(retryable), retry_after
    )


class ServiceManager:
    def __init__(self, settings, coordinator, client=None):
        self.settings, self.coordinator, self.client = settings, coordinator, client

    async def status(self):
        result = await self.coordinator.call("status", {})
        return {"services": [self.public_status(item) for item in result["services"]]}

    @staticmethod
    def public_status(item):
        return {
            key: item[key]
            for key in ["service", "state", "code", "retry_at", "updated_at"]
            if key in item
        }

    async def report(self, service, failure=None, emit=lambda event: None):
        result = await self.coordinator.call(
            "report",
            {"service": service, "failure": failure.public() if failure else None},
        )
        emit(
            {
                "type": "service_status",
                "services": [self.public_status(result["service"])],
            }
        )
        if (
            result["transition"]
            and self.settings.owner_alert_email
            and self.settings.resend_api_key
            and self.client
        ):
            try:
                await self.client.post(
                    "https://api.resend.com/emails",
                    headers={"Authorization": f"Bearer {self.settings.resend_api_key}"},
                    json={
                        "from": self.settings.alert_from_email,
                        "to": self.settings.owner_alert_email,
                        "subject": f"Portfolio service {result['transition']}: {service}",
                        "text": f"{service}: {result['service']['state']}.\nCode: {failure.code if failure else 'recovered'}.\nUTC: {datetime.now(timezone.utc).isoformat()}\nNo visitor content is included.",
                    },
                    timeout=5,
                )
            except httpx.HTTPError:
                pass
        return result

    async def run(
        self, service, operation, emit=lambda event: None, *, allow_cached=False
    ):
        try:
            checked = await self.coordinator.call("check", {"service": service})
        except Rejected as error:
            if not allow_cached:
                raise classify(error, service) from None
            # A warm last-good cache can answer without bypassing the circuit.
            token = CACHE_OFFLINE.set(True)
            try:
                result = await operation()
                if not isinstance(result, dict) or result.get("cache_status") not in {
                    "hit",
                    "stale",
                }:
                    raise classify(error, service)
                emit(
                    {
                        "type": "service_event",
                        "service": service,
                        "action": "cache_fallback",
                        "failure": classify(error, service).public(),
                        "observed_at": result.get("observed_at"),
                    }
                )
                return {**result, "cache_failure": classify(error, service).public()}
            except (ValueError, httpx.HTTPError):
                raise classify(error, service) from None
            finally:
                CACHE_OFFLINE.reset(token)

        async def checked_operation():
            token = CACHE_FORCE_REFRESH.set(bool(checked.get("probe")))
            try:
                return await operation()
            finally:
                CACHE_FORCE_REFRESH.reset(token)

        for attempt in range(self.settings.provider_retries + 1):
            try:
                result = await checked_operation()
                if isinstance(result, dict) and result.get("cache_status") == "stale":
                    failure = ProviderFailure(
                        service,
                        **{
                            key: value
                            for key, value in result.get("cache_failure", {}).items()
                            if key in {"code", "retryable", "retry_after"}
                        },
                    )
                    await self.report(service, failure, emit)
                    emit(
                        {
                            "type": "service_event",
                            "service": service,
                            "action": "cache_fallback",
                            "failure": failure.public(),
                            "observed_at": result.get("observed_at"),
                        }
                    )
                else:
                    await self.report(service, emit=emit)
                return result
            except asyncio.CancelledError:
                raise
            except Exception as error:
                failure = classify(error, service)
                if failure.retryable and attempt < self.settings.provider_retries:
                    emit(
                        {
                            "type": "service_event",
                            "service": service,
                            "action": "retry",
                            "attempt": attempt + 1,
                            "failure": failure.public(),
                        }
                    )
                    await asyncio.sleep(
                        self.settings.retry_base_seconds
                        * (2**attempt)
                        * random.uniform(0.75, 1.25)
                    )
                    continue
                if failure.code not in {
                    "budget_exhausted",
                    "busy",
                    "invalid_admission",
                }:
                    await self.report(service, failure, emit)
                emit(
                    {
                        "type": "service_event",
                        "service": service,
                        "action": "unavailable",
                        "failure": failure.public(),
                    }
                )
                raise failure from None
