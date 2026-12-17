from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel


class IntegrityStatus(str, Enum):
    verified = "verified"
    failed = "failed"
    missing = "missing"
    needs_reverification = "needs_reverification"


class EvidenceIntegrityItem(BaseModel):
    span_id: UUID
    claim_id: UUID
    claim_key: str
    claim_version_id: UUID
    document_id: UUID
    document_title: str
    document_version_id: UUID
    version_number: int
    is_current_document_version: bool
    char_start: int
    char_end: int
    excerpt: str
    excerpt_sha256: str
    locator: Optional[str] = None
    stored_integrity_ok: bool
    computed_integrity_ok: bool
    status: IntegrityStatus
    reason: str


class IntegrityHistoryItem(BaseModel):
    id: UUID
    action: str
    actor_email: Optional[str] = None
    metadata: Dict[str, Any] = {}
    created_at: datetime


class EvidenceIntegrityReport(BaseModel):
    total_spans: int
    verified_count: int
    failed_count: int
    missing_count: int
    needs_reverification_count: int
    items: List[EvidenceIntegrityItem] = []
    history: List[IntegrityHistoryItem] = []


class ReverifyRequest(BaseModel):
    realign_to_current: bool = False
