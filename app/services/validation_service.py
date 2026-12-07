"""Server-side submission recording and independent validation service."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from app.models.employee import Employee
from app.models.submission import (
    Submission,
    SubmissionApprovalStatus,
    TestExecutionResult,
    TestOutcome,
    ValidationStatus,
)
from app.models.task import Task, TaskStatus
from app.models.testcase import TestCase
from app.services.exceptions import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationRuleError,
)
from app.services.workflow_service import get_unmet_dependencies, record_event
from app.validators.base_validator import (
    BaseValidator,
    RunnerUnavailableError,
    TestCaseSpec,
    ValidationExecutionContext,
)
from app.validators.python_validator import PythonValidator


def create_submission(
    db: Session,
    *,
    task_id: str,
    employee_id: str,
    artifact_type: str,
    artifact_reference: str,
    content: str,
    notes: str = "",
) -> Submission:
    """Create a versioned submission after checking authorization and task dependencies."""
    if not content.strip():
        raise ValidationRuleError("Submission content must not be empty")

    task = db.get(Task, task_id)
    if task is None:
        raise NotFoundError(f"Task '{task_id}' not found")

    employee = db.get(Employee, employee_id)
    if employee is None:
        raise NotFoundError(f"Employee '{employee_id}' not found")

    if task.assigned_employee_id != employee_id:
        raise ForbiddenError(
            f"Employee '{employee_id}' is not authorized to submit for task '{task_id}'"
        )

    if task.status in {TaskStatus.APPROVED.value, TaskStatus.CANCELLED.value}:
        raise ConflictError(f"Cannot submit to a task with status '{task.status}'")

    unmet = get_unmet_dependencies(db, task)
    if unmet:
        raise ConflictError(
            f"Task '{task_id}' is blocked by unapproved dependencies: {', '.join(unmet)}"
        )

    max_version = db.scalar(
        select(func.coalesce(func.max(Submission.version), 0)).where(
            Submission.task_id == task_id
        )
    )
    next_version = int(max_version or 0) + 1

    submission = Submission(
        id=f"sub-{uuid.uuid4().hex[:12]}",
        task_id=task_id,
        employee_id=employee_id,
        version=next_version,
        artifact_type=artifact_type,
        artifact_reference=artifact_reference.strip(),
        content=content,
        notes=notes,
        validation_status=ValidationStatus.PENDING.value,
        approval_status=SubmissionApprovalStatus.PENDING.value,
    )
    db.add(submission)
    task.status = TaskStatus.SUBMITTED.value

    record_event(
        db,
        event_type="SUBMISSION_CREATED",
        entity_type="submission",
        entity_id=submission.id,
        actor_id=employee_id,
        details={
            "task_id": task_id,
            "version": next_version,
            "artifact_reference": submission.artifact_reference,
        },
    )
    db.commit()
    return get_submission(db, submission.id)


def get_submission(db: Session, submission_id: str) -> Submission:
    submission = db.scalar(
        select(Submission)
        .options(
            selectinload(Submission.test_results),
            selectinload(Submission.approval),
        )
        .where(Submission.id == submission_id)
    )
    if submission is None:
        raise NotFoundError(f"Submission '{submission_id}' not found")
    return submission


def validate_submission(
    db: Session,
    submission_id: str,
    validator: BaseValidator | None = None,
) -> Submission:
    """Independently run enabled acceptance tests in isolation and record results."""
    submission = get_submission(db, submission_id)
    task = db.get(Task, submission.task_id)
    if task is None:
        raise NotFoundError(f"Task '{submission.task_id}' not found")

    if submission.approval_status == SubmissionApprovalStatus.APPROVED.value:
        raise ConflictError("Approved submissions cannot be re-validated")

    enabled_tests = list(
        db.scalars(
            select(TestCase)
            .where(TestCase.task_id == task.id, TestCase.enabled.is_(True))
            .order_by(TestCase.created_at, TestCase.id)
        ).all()
    )

    mandatory_tests = [tc for tc in enabled_tests if tc.is_mandatory]
    if not mandatory_tests:
        submission.validation_status = ValidationStatus.INVALID_CONFIGURATION.value
        submission.failure_details = (
            "No mandatory acceptance test cases are enabled for this task. "
            "Project manager must configure mandatory acceptance tests."
        )
        submission.validated_at = datetime.now(timezone.utc)
        task.status = TaskStatus.BLOCKED.value
        record_event(
            db,
            event_type="VALIDATION_INVALID_CONFIGURATION",
            entity_type="submission",
            entity_id=submission.id,
            actor_id="validation-server",
            details={"task_id": task.id},
        )
        db.commit()
        return get_submission(db, submission.id)

    submission.validation_status = ValidationStatus.VALIDATING.value
    task.status = TaskStatus.VALIDATING.value
    db.flush()

    runner = validator or PythonValidator()
    context = ValidationExecutionContext(
        submission_id=submission.id,
        task_id=task.id,
        artifact_type=submission.artifact_type,
        artifact_reference=submission.artifact_reference,
        content=submission.content,
        test_cases=[
            TestCaseSpec(
                id=tc.id,
                name=tc.name,
                test_type=tc.test_type,
                is_mandatory=tc.is_mandatory,
                timeout_seconds=tc.timeout_seconds,
                input_data=tc.input_data,
                expected_result=tc.expected_result,
            )
            for tc in enabled_tests
        ],
    )

    try:
        test_outcomes = runner.validate(context)
    except RunnerUnavailableError as exc:
        submission.validation_status = ValidationStatus.RUNNER_UNAVAILABLE.value
        submission.failure_details = str(exc)
        submission.validated_at = datetime.now(timezone.utc)
        task.status = TaskStatus.SUBMITTED.value
        record_event(
            db,
            event_type="VALIDATION_RUNNER_UNAVAILABLE",
            entity_type="submission",
            entity_id=submission.id,
            actor_id="validation-server",
            details={"error": str(exc)},
        )
        db.commit()
        raise ServiceUnavailableError(str(exc)) from exc

    # Clear any prior results for this submission before saving fresh execution records.
    db.execute(
        delete(TestExecutionResult).where(TestExecutionResult.submission_id == submission.id)
    )

    mandatory_passed = 0
    mandatory_failed = 0
    optional_passed = 0
    optional_failed = 0
    failure_lines: list[str] = []

    for outcome in test_outcomes:
        passed = outcome.status == TestOutcome.PASS.value
        if outcome.is_mandatory:
            if passed:
                mandatory_passed += 1
            else:
                mandatory_failed += 1
                failure_lines.append(
                    f"[MANDATORY {outcome.status}] {outcome.test_name}: {outcome.error_message}"
                )
        else:
            if passed:
                optional_passed += 1
            else:
                optional_failed += 1

        db.add(
            TestExecutionResult(
                id=f"res-{uuid.uuid4().hex[:12]}",
                submission_id=submission.id,
                test_case_id=outcome.test_case_id,
                test_name=outcome.test_name,
                is_mandatory=outcome.is_mandatory,
                status=outcome.status,
                actual_output=outcome.actual_output,
                error_message=outcome.error_message,
                stdout=outcome.stdout,
                stderr=outcome.stderr,
                execution_time_ms=outcome.execution_time_ms,
            )
        )

    is_satisfactory = mandatory_failed == 0 and mandatory_passed == len(mandatory_tests)
    final_validation_status = (
        ValidationStatus.SATISFACTORY.value
        if is_satisfactory
        else ValidationStatus.UNSATISFACTORY.value
    )

    submission.validation_status = final_validation_status
    submission.mandatory_passed = mandatory_passed
    submission.mandatory_failed = mandatory_failed
    submission.optional_passed = optional_passed
    submission.optional_failed = optional_failed
    submission.failure_details = "\n".join(failure_lines)
    submission.validated_at = datetime.now(timezone.utc)
    task.status = (
        TaskStatus.SATISFACTORY.value if is_satisfactory else TaskStatus.UNSATISFACTORY.value
    )

    record_event(
        db,
        event_type="VALIDATION_COMPLETED",
        entity_type="submission",
        entity_id=submission.id,
        actor_id="validation-server",
        details={
            "task_id": task.id,
            "validation_status": final_validation_status,
            "mandatory_passed": mandatory_passed,
            "mandatory_failed": mandatory_failed,
            "optional_passed": optional_passed,
            "optional_failed": optional_failed,
        },
    )
    db.commit()
    return get_submission(db, submission.id)
