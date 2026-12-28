from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .api import router
from .core.config import settings

app = FastAPI(title="Nifty 100 data platform", docs_url="/api/docs", openapi_url="/api/openapi.json")


@app.middleware("http")
async def require_app_header(request: Request, call_next):
    """Another website can make the browser post here, but it cannot add this header."""
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-app") != "nifty100":
        return JSONResponse({"detail": "Missing X-App header"}, status_code=403)
    return await call_next(request)


app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings().allowed_hosts.split(","))
app.include_router(router, prefix="/api/v1")
