"""Local Phase 6.1 entry point. Build web/ first."""

from pathlib import Path

from fastapi import Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from easehr.main import create_app

OUTPUT = Path(__file__).resolve().parents[1] / "web" / "out"
app = create_app()
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
app.mount("/_next/static", StaticFiles(directory=OUTPUT / "_next/static"))


@app.middleware("http")
async def local_browser(request: Request, call_next):
    if not request.client or request.client.host not in {"127.0.0.1", "::1"}:
        return Response(status_code=403)
    if request.method == "POST" and (
        request.headers.get("host") not in {"127.0.0.1:8000", "localhost:8000"}
        or request.headers.get("origin") != f"http://{request.headers.get('host')}"
    ):
        return Response(status_code=403)
    return await call_next(request)


def browser_page(filename: str):
    return FileResponse(
        OUTPUT / filename,
        headers={
            "Content-Security-Policy": (
                "default-src 'none'; script-src 'self'; style-src 'self'; "
                "font-src 'self'; img-src 'self'; connect-src 'self'; "
                "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
            ),
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
        },
    )


@app.get("/icon.svg", include_in_schema=False)
async def icon():
    return FileResponse(OUTPUT / "icon.svg")


@app.get("/", include_in_schema=False)
async def verification_page():
    return browser_page("index.html")


@app.get("/preview", include_in_schema=False)
async def workspace_preview():
    return browser_page("preview.html")
