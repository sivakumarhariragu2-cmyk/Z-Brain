from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.core.security import AuthenticatedUser, get_current_user
from app.db.session import rls_session
from app.schemas.simulations import (
    SimulationCreateRequest,
    SimulationDecisionRequest,
    SimulationDetailResponse,
    SimulationSummary,
)
from app.services import simulations as sim_service

router = APIRouter(prefix="/orgs/{org_id}/simulations", tags=["simulations"])


@router.get("", response_model=List[SimulationSummary])
def list_simulations(
    org_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> List[SimulationSummary]:
    with rls_session(user) as db:
        return sim_service.list_simulations(db, user, org_id)


@router.post("", response_model=SimulationDetailResponse, status_code=status.HTTP_201_CREATED)
def create_simulation(
    org_id: UUID,
    payload: SimulationCreateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> SimulationDetailResponse:
    with rls_session(user) as db:
        return sim_service.create_simulation(db, user, org_id, payload)


@router.get("/{sim_id}", response_model=SimulationDetailResponse)
def get_simulation(
    org_id: UUID,
    sim_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> SimulationDetailResponse:
    with rls_session(user) as db:
        return sim_service.get_simulation_detail(db, user, org_id, sim_id)


@router.post("/{sim_id}/run", response_model=SimulationDetailResponse)
def run_simulation(
    org_id: UUID,
    sim_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> SimulationDetailResponse:
    with rls_session(user) as db:
        return sim_service.run_simulation(db, user, org_id, sim_id)


@router.post("/{sim_id}/approve", response_model=SimulationDetailResponse)
def approve_simulation(
    org_id: UUID,
    sim_id: UUID,
    payload: SimulationDecisionRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> SimulationDetailResponse:
    with rls_session(user) as db:
        return sim_service.approve_and_apply_simulation(db, user, org_id, sim_id, payload)


@router.post("/{sim_id}/reject", response_model=SimulationDetailResponse)
def reject_simulation(
    org_id: UUID,
    sim_id: UUID,
    payload: SimulationDecisionRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> SimulationDetailResponse:
    with rls_session(user) as db:
        return sim_service.reject_simulation(db, user, org_id, sim_id, payload)
