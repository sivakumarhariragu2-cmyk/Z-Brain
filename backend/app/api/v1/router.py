from fastapi import APIRouter

from app.core.config import settings
from app.api.v1 import (
    answers,
    auth,
    blast_radius,
    claims,
    contradictions,
    documents,
    evidence,
    feedback,
    gap_interviews,
    invitations,
    knowledge_debt,
    lineage,
    orgs,
    simulations,
    time_machine,
)

api_router = APIRouter()


@api_router.get("/health", tags=["system"])
def health_check() -> dict:
    return {
        "status": "ok",
        "service": "zbrain-api",
        "phase": 13,
        "cors": {
            "allowed_origins": settings.cors_origin_list,
            "regex_configured": bool(settings.CORS_ORIGIN_REGEX.strip()),
            "regex_compiled": settings.cors_regex_valid,
        },
    }


api_router.include_router(auth.router)
api_router.include_router(orgs.router)
api_router.include_router(invitations.router)
api_router.include_router(documents.router)
api_router.include_router(claims.router)
api_router.include_router(contradictions.router)
api_router.include_router(answers.router)
api_router.include_router(blast_radius.router)
api_router.include_router(lineage.router)
api_router.include_router(time_machine.router)
api_router.include_router(simulations.router)
api_router.include_router(evidence.router)
api_router.include_router(feedback.router)
api_router.include_router(knowledge_debt.router)
api_router.include_router(gap_interviews.router)
