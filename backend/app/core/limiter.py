from slowapi import Limiter
from slowapi.util import get_remote_address


def caller(request):
    return (
        request.headers.get("x-gateway-ip")
        if getattr(request.state, "gateway", False)
        else get_remote_address(request)
    )


limiter = Limiter(key_func=caller)
