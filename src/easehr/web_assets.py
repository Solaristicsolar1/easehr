"""Static export for the two local entry points in a source checkout."""

from pathlib import Path

from fastapi.responses import FileResponse

OUTPUT = Path(__file__).resolve().parents[2] / "web" / "out"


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
