from fastapi import Request
from slowapi import Limiter


def get_client_ip(request: Request) -> str:
    """
    Determine the real client IP:
    1. Behind a Cloudflare proxy: `CF-Connecting-IP`
    2. Normal reverse proxy or Railway: the first IP in `X-Forwarded-For`
    3. Local development fallback: `request.client.host`
    """
    cf_ip = request.headers.get("CF-Connecting-IP")
    if cf_ip:
        return cf_ip.strip()

    forwarded_for = request.headers.get("X-Forwarded-For")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()

    return request.client.host if request.client else "unknown"


limiter = Limiter(key_func=get_client_ip)