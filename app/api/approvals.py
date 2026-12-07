"""Submission approval and rejection API endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.submission_schema import (
    ApprovalActionRequest,
    ApprovalResponse,
    RejectionActionRequest,
)
from app.services import approval_service

router = APIRouter(prefix="/api/submissions", tags=["Approvals"])


@router.post("/{submission_id}/approve", response_model=ApprovalResponse)
def approve_submission(
    submission_id: str,
    payload: ApprovalActionRequest,
    db: Session = Depends(get_db),
) -> ApprovalResponse:
    approval = approval_service.approve_submission(
        db,
        submission_id=submission_id,
        reviewer_id=payload.reviewer_id,
        reason=payload.reason,
    )
    return ApprovalResponse.model_validate(approval)


@router.post("/{submission_id}/reject", response_model=ApprovalResponse)
def reject_submission(
    submission_id: str,
    payload: RejectionActionRequest,
    db: Session = Depends(get_db),
) -> ApprovalResponse:
    approval = approval_service.reject_submission(
        db,
        submission_id=submission_id,
        reviewer_id=payload.reviewer_id,
        reason=payload.reason,
    )
    return ApprovalResponse.model_validate(approval)
