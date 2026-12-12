from fastapi import Request
from app.resilience.coordinator import Rejected
from app.resilience.services import classify
from fastapi.responses import JSONResponse


async def admit(request: Request, kind: str):
    coordinator = request.app.state.coordinator
    if getattr(request.state, "gateway", False):
        if kind == "contact":
            return None
        lease = request.headers.get("x-gateway-lease", "")
    else:
        ip = request.client.host if request.client else "unknown"
        visitor = request.cookies.get("portfolio_local_visitor") or ip
        result = await coordinator.call(
            "admit", {"kind": kind, "ip": ip, "visitor": visitor}
        )
        lease = result.get("lease_id")
    if lease:
        claimed = await coordinator.call("claim", {"lease_id": lease})
        request.state.admission_timeout = claimed.get("remaining_seconds", 90)
    elif kind == "chat":
        raise Rejected("invalid_admission", 1)
    return lease


def rejected(error):
    failure = classify(error, "Chat")
    return JSONResponse(
        failure.public(),
        status_code=429
        if failure.code in {"rate_limited", "busy", "budget_exhausted"}
        else 503,
        headers={"Retry-After": str(failure.retry_after or 30)},
    )
