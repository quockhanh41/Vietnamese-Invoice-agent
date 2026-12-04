"""The FastAPI application — routes split for real (design §11.2).

Project A's API was one 643-line module beside an empty `routes/` package. This
one is split from the first commit, one module per route group.

NO GLOBAL `ValueError` HANDLER, deliberately. It would catch genuine bugs and
serve them as 422 client errors — the API equivalent of a bare `except`. M5-B's
review found a bare `assert` in `serial_join` that killed a whole batch and was
invisible under replay; a broad handler here is the same mistake with a
friendlier status code. Routes raise `HTTPException` at the call site instead.
"""

import pathlib
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from invoice_agent.api.routes import health
from invoice_agent.tools.guards import GuardDenied

STATIC_DIR = pathlib.Path(__file__).resolve().parent / "static"


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(GuardDenied)
    def _guard_denied(_request: Request, exc: GuardDenied) -> JSONResponse:
        # 409, not 500. The guard refusing is the system working; a 500 would
        # read as a bug and bury a working safety control in the logs. The
        # guard has already written its own `audit_log` row on its own
        # connection, so the refusal is durable regardless of this response.
        return JSONResponse(status_code=409, content={"detail": str(exc)})


def install_security_headers(app: FastAPI) -> None:
    @app.middleware("http")
    async def _security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), geolocation=(), microphone=()"
        )
        return response


def create_app() -> FastAPI:
    app = FastAPI(
        title="Vietnamese Invoice & Expense Agent",
        version="0.1.0",
    )
    install_error_handlers(app)
    install_security_headers(app)
    app.include_router(health.router)

    from invoice_agent.api.routes import approvals, batches, invoices, reports

    app.include_router(invoices.router)
    app.include_router(reports.router)
    app.include_router(approvals.router)
    app.include_router(batches.router)

    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        target = STATIC_DIR / "index.html"
        if not target.is_file():
            raise HTTPException(status_code=404, detail="web UI not built")
        return FileResponse(target, media_type="text/html; charset=utf-8")

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon() -> FileResponse:
        target = STATIC_DIR / "favicon.ico"
        if not target.is_file():
            raise HTTPException(status_code=404, detail="favicon not found")
        return FileResponse(target, media_type="image/x-icon")

    return app


app = create_app()
