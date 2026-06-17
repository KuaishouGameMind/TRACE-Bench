"""FastAPI service entry point: middleware, route registration, global exception handler, GET /health."""

import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.api.v1 import arag as arag_router_module
from app.core.config import get_settings
from app.core.logging_config import setup_logging
from app.core.request_context import request_id_var
from app.tools import arag_cli

_settings = get_settings()
setup_logging(level=_settings.log_level, log_dir=_settings.log_dir)

logger = logging.getLogger(__name__)

ARAG_CLI_VERSION = "1.1.1"


class RequestIDMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id
        token = request_id_var.set(request_id)
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        response.headers["X-Request-ID"] = request_id
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("arag-api starting up (version=%s)", ARAG_CLI_VERSION)
    yield
    logger.info("arag-api shutting down")


app = FastAPI(
    title="ARAG API",
    description="arag-cli HTTP API service",
    version=ARAG_CLI_VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RequestIDMiddleware)

app.include_router(arag_router_module.router)


@app.get("/health")
async def health_check():
    cli_health = await arag_cli.health_check()
    overall_status = "degraded" if cli_health.get("status") == "unavailable" else "ok"
    return {
        "status": overall_status,
        "version": ARAG_CLI_VERSION,
        "arag_cli": cli_health,
    }


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "unknown")
    logger.exception("Unhandled error request_id=%s: %s", request_id, exc)
    return JSONResponse(
        status_code=500,
        content={
            "code": 500,
            "data": {},
            "text": "",
            "message": f"internal error: {request_id}",
            "request_id": request_id,
        },
    )