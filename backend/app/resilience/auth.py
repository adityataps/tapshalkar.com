"""Authenticate the gateway and bind admission identities to exact request bytes."""

import hashlib
import hmac
import time


def sign(secret, method, path, body, *, lease="", visitor="", ip="", now=None):
    headers = {
        "x-gateway-time": str(int(time.time() if now is None else now)),
        "x-gateway-lease": lease,
        "x-gateway-visitor": visitor,
        "x-gateway-ip": ip,
    }
    payload = "\n".join(
        [
            headers["x-gateway-time"],
            method,
            path,
            hashlib.sha256(body).hexdigest(),
            lease,
            visitor,
            ip,
        ]
    )
    headers["x-gateway-signature"] = hmac.new(
        secret.encode(), payload.encode(), hashlib.sha256
    ).hexdigest()
    return headers


def verify(secret, method, path, body, headers, *, now=None):
    if not secret:
        return False
    try:
        timestamp = int(headers.get("x-gateway-time", ""))
        if abs((time.time() if now is None else now) - timestamp) > 30:
            return False
        expected = sign(
            secret,
            method,
            path,
            body,
            lease=headers.get("x-gateway-lease", ""),
            visitor=headers.get("x-gateway-visitor", ""),
            ip=headers.get("x-gateway-ip", ""),
            now=timestamp,
        )
        return hmac.compare_digest(
            expected["x-gateway-signature"], headers.get("x-gateway-signature", "")
        )
    except (ValueError, TypeError):
        return False
