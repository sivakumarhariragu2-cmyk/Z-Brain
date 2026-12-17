from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status

from app.core.security import AuthenticatedUser, get_current_user
from app.db.session import rls_session
from app.schemas.documents import (
    DocumentDetailResponse,
    DocumentSourceType,
    DocumentSummary,
    DocumentUploadResponse,
    OCRVerifyRequest,
)
from app.services import documents as doc_service

router = APIRouter(prefix="/orgs/{org_id}/documents", tags=["documents"])


@router.get("", response_model=List[DocumentSummary])
def list_documents(
    org_id: UUID,
    search: Optional[str] = Query(default=None),
    doc_status: Optional[str] = Query(default=None, alias="status"),
    source_type: Optional[str] = Query(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
) -> List[DocumentSummary]:
    with rls_session(user) as db:
        return doc_service.list_documents(
            db, user, org_id, search=search, doc_status=doc_status, source_type=source_type
        )


@router.post("/upload", response_model=DocumentUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    org_id: UUID,
    file: UploadFile = File(...),
    title: Optional[str] = Form(default=None),
    source_type: DocumentSourceType = Form(default=DocumentSourceType.upload),
    document_id: Optional[UUID] = Form(default=None),
    max_chars: int = Form(default=1200, ge=200, le=4000),
    overlap_chars: int = Form(default=150, ge=0, le=1000),
    user: AuthenticatedUser = Depends(get_current_user),
) -> DocumentUploadResponse:
    file_bytes = await file.read()
    with rls_session(user) as db:
        return doc_service.upload_document(
            db=db,
            user=user,
            org_id=org_id,
            filename=file.filename or "document.txt",
            file_bytes=file_bytes,
            title=title,
            source_type=source_type,
            document_id=document_id,
            max_chars=max_chars,
            overlap_chars=overlap_chars,
        )


@router.get("/{doc_id}", response_model=DocumentDetailResponse)
def get_document(
    org_id: UUID,
    doc_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> DocumentDetailResponse:
    with rls_session(user) as db:
        return doc_service.get_document_detail(db, user, org_id, doc_id)


@router.post("/{doc_id}/reprocess", response_model=DocumentDetailResponse)
def reprocess_document(
    org_id: UUID,
    doc_id: UUID,
    max_chars: int = Query(default=1200, ge=200, le=4000),
    overlap_chars: int = Query(default=150, ge=0, le=1000),
    user: AuthenticatedUser = Depends(get_current_user),
) -> DocumentDetailResponse:
    with rls_session(user) as db:
        return doc_service.reprocess_document(
            db, user, org_id, doc_id, max_chars=max_chars, overlap_chars=overlap_chars
        )


@router.post("/{doc_id}/verify-ocr", response_model=DocumentDetailResponse)
def verify_ocr(
    org_id: UUID,
    doc_id: UUID,
    payload: OCRVerifyRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> DocumentDetailResponse:
    with rls_session(user) as db:
        return doc_service.verify_ocr_document(db, user, org_id, doc_id, payload)
