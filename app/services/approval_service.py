"""Submission approval and rejection service with strict governance checks."""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.approval import Approval
from app.models.submission import SubmissionApprovalStatus, ValidationStatus
from app.models.task import Task, TaskStatus
from app.services.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationRuleError,
)
from app.services.validation_service import get_submission
from app.services.workflow_service import record_event, refresh_dependent_tasks


def _verify_reviewer(reviewer_id: str, submission_employee_id: str) -> str:
    reviewer = reviewer_id.strip()
    if not reviewer:
        raise ValidationRuleError("reviewer_id is required")
    if reviewer == submission_employee_id:
        raise ForbiddenError("Employees are not permitted to approve or reject their own work")
    allowed = get_settings().authorized_reviewer_list
    if reviewer not in allowed:
        raise ForbiddenError(f"Reviewer '{reviewer}' is not authorized to approve or reject submissions")
    return reviewer


def approve_submission(
    db: Session,
    *,
    submission_id: str,
    reviewer_id: str,
    reason: str = "All mandatory acceptance tests passed.",
) -> Approval:
    """Approve a SATISFACTORY submission and unblock eligible downstream tasks."""
    submission = get_submission(db, submission_id)
    task = db.get(Task, submission.task_id)
    if task is None:
        raise NotFoundError(f"Task '{submission.task_id}' not found")

    reviewer = _verify_reviewer(reviewer_id, submission.employee_id)

    if submission.approval is not None or submission.approval_status != SubmissionApprovalStatus.PENDING.value:
        raise ConflictError(
            f"Submission '{submission_id}' already has an approval decision: {submission.approval_status}"
        )

    if submission.validation_status in {
        ValidationStatus.PENDING.value,
        ValidationStatus.VALIDATING.value,
    }:
        raise ConflictError("Submission cannot be approved before server-side validation completes")

    if submission.validation_status != ValidationStatus.SATISFACTORY.value:
        raise ConflictError(
            f"Submission cannot be approved because validation status is '{submission.validation_status}'"
        )

    if submission.mandatory_failed > 0 or not submission.test_results:
        raise ConflictError(
            "Submission cannot be approved without recorded passing mandatory test results"
        )

    if task.status == TaskStatus.APPROVED.value:
        raise ConflictError(f"Task '{task.id}' is already approved")

    approval = Approval(
        id=f"apr-{uuid.uuid4().hex[:12]}",
        submission_id=submission.id,
        task_id=task.id,
        reviewer_id=reviewer,
        decision="APPROVED",
        reason=reason.strip() or "Approved",
    )
    db.add(approval)
    submission.approval_status = SubmissionApprovalStatus.APPROVED.value
    task.status = TaskStatus.APPROVED.value

    record_event(
        db,
        event_type="SUBMISSION_APPROVED",
        entity_type="approval",
        entity_id=approval.id,
        actor_id=reviewer,
        details={
            "submission_id": submission.id,
            "task_id": task.id,
            "version": submission.version,
            "reason": approval.reason,
        },
    )
    unblocked = refresh_dependent_tasks(db, actor_id=reviewer)
    if unblocked:
        record_event(
            db,
            event_type="WORKFLOW_PROGRESSED",
            entity_type="task",
            entity_id=task.id,
            actor_id=reviewer,
            details={"unblocked_tasks": unblocked},
        )
    db.commit()
    db.refresh(approval)
    return approval


def reject_submission(
    db: Session,
    *,
    submission_id: str,
    reviewer_id: str,
    reason: str,
) -> Approval:
    """Reject a submission with an actionable reason and return the task for resubmission."""
    if not reason.strip():
        raise ValidationRuleError("A rejection reason is required")

    submission = get_submission(db, submission_id)
    task = db.get(Task, submission.task_id)
    if task is None:
        raise NotFoundError(f"Task '{submission.task_id}' not found")

    reviewer = _verify_reviewer(reviewer_id, submission.employee_id)

    if submission.approval is not None or submission.approval_status != SubmissionApprovalStatus.PENDING.value:
        raise ConflictError(
            f"Submission '{submission_id}' already has an approval decision: {submission.approval_status}"
        )

    approval = Approval(
        id=f"apr-{uuid.uuid4().hex[:12]}",
        submission_id=submission.id,
        task_id=task.id,
        reviewer_id=reviewer,
        decision="REJECTED",
        reason=reason.strip(),
    )
    db.add(approval)
    submission.approval_status = SubmissionApprovalStatus.REJECTED.value
    task.status = TaskStatus.UNSATISFACTORY.value

    record_event(
        db,
        event_type="SUBMISSION_REJECTED",
        entity_type="approval",
        entity_id=approval.id,
        actor_id=reviewer,
        details={
            "submission_id": submission.id,
            "task_id": task.id,
            "version": submission.version,
            "reason": approval.reason,
        },
    )
    db.commit()
    db.refresh(approval)
    return approval
