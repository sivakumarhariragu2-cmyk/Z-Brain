from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import settings

app = FastAPI(
    title="Z-Brain API",
    description="Continuous Integration for Company Knowledge — Phase 1 Foundation",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_origin_regex=settings.CORS_ORIGIN_REGEX or None,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", tags=["system"])
def root_status() -> dict:
    return {
        "status": "ok",
        "service": "zbrain-api",
        "health": "/api/v1/health",
    }


app.include_router(api_router, prefix="/api/v1")
