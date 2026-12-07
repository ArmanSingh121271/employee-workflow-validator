"""Submission and server-side validation API endpoints."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.submission_schema import (
    SubmissionCreate,
    SubmissionResponse,
    TestExecutionResultResponse,
)
from app.services import task_service, validation_service

router = APIRouter(tags=["Submissions"])


@router.post(
    "/api/tasks/{task_id}/submissions",
    response_model=SubmissionResponse,
    status_code=status.HTTP_201_CREATED,
)
def submit_deliverable(
    task_id: str,
    payload: SubmissionCreate,
    db: Session = Depends(get_db),
) -> SubmissionResponse:
    submission = validation_service.create_submission(
        db,
        task_id=task_id,
        employee_id=payload.employee_id,
        artifact_type=payload.artifact_type,
        artifact_reference=payload.artifact_reference,
        content=payload.content,
        notes=payload.notes,
    )
    return SubmissionResponse.model_validate(submission)


@router.get("/api/tasks/{task_id}/submissions", response_model=list[SubmissionResponse])
def list_task_submissions(
    task_id: str, db: Session = Depends(get_db)
) -> list[SubmissionResponse]:
    task = task_service.get_task(db, task_id)
    return [SubmissionResponse.model_validate(sub) for sub in task.submissions]


@router.get("/api/submissions/{submission_id}", response_model=SubmissionResponse)
def get_submission(submission_id: str, db: Session = Depends(get_db)) -> SubmissionResponse:
    submission = validation_service.get_submission(db, submission_id)
    return SubmissionResponse.model_validate(submission)


@router.post("/api/submissions/{submission_id}/validate", response_model=SubmissionResponse)
def validate_submission(
    submission_id: str, db: Session = Depends(get_db)
) -> SubmissionResponse:
    submission = validation_service.validate_submission(db, submission_id)
    return SubmissionResponse.model_validate(submission)


@router.get(
    "/api/submissions/{submission_id}/results",
    response_model=list[TestExecutionResultResponse],
)
def get_submission_results(
    submission_id: str, db: Session = Depends(get_db)
) -> list[TestExecutionResultResponse]:
    submission = validation_service.get_submission(db, submission_id)
    return [TestExecutionResultResponse.model_validate(r) for r in submission.test_results]
