import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import api_router
from app.core.config import settings

logger = logging.getLogger(__name__)

app = FastAPI(
    title="Z-Brain API",
    description="Continuous Integration for Company Knowledge — Phase 1 Foundation",
    version="0.1.0",
)

@app.middleware("http")
async def catch_unhandled_exceptions(request: Request, call_next):
    # Registered before CORSMiddleware so it executes inside CORSMiddleware and 500s keep CORS headers.
    try:
        return await call_next(request)
    except Exception:
        logger.exception("Unhandled server error on %s %s", request.method, request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_origin_regex=settings.cors_origin_regex_value,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

logger.info(
    "CORS configured: allowed_origins=%s regex_configured=%s regex_compiled=%s",
    settings.cors_origin_list,
    bool(settings.CORS_ORIGIN_REGEX.strip()),
    settings.cors_regex_valid,
)


@app.get("/", tags=["system"])
def root_status() -> dict:
    return {
        "status": "ok",
        "service": "zbrain-api",
        "health": "/api/v1/health",
    }


app.include_router(api_router, prefix="/api/v1")
