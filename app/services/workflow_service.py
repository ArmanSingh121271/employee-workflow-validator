"""Workflow orchestration, dependency enforcement, and audit event logging."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.approval import WorkflowEvent
from app.models.employee import Employee
from app.models.submission import Submission, SubmissionApprovalStatus, ValidationStatus
from app.models.task import Task, TaskStatus


def record_event(
    db: Session,
    event_type: str,
    entity_type: str,
    entity_id: str,
    actor_id: str,
    details: dict[str, Any] | None = None,
) -> WorkflowEvent:
    """Append an immutable audit event to the current database transaction."""
    event = WorkflowEvent(
        id=f"evt-{uuid.uuid4().hex[:12]}",
        event_type=event_type,
        entity_type=entity_type,
        entity_id=entity_id,
        actor_id=actor_id,
        details=details or {},
    )
    db.add(event)
    return event


def get_unmet_dependencies(db: Session, task: Task) -> list[str]:
    """Return dependency task IDs that have not yet reached APPROVED status."""
    deps = task.dependencies or []
    if not deps:
        return []
    rows = db.scalars(select(Task).where(Task.id.in_(deps))).all()
    status_map = {t.id: t.status for t in rows}
    unmet: list[str] = []
    for dep_id in deps:
        if status_map.get(dep_id) != TaskStatus.APPROVED.value:
            unmet.append(dep_id)
    return unmet


def refresh_dependent_tasks(db: Session, actor_id: str) -> list[str]:
    """Unblock any BLOCKED tasks whose upstream dependencies are all APPROVED."""
    blocked_tasks = db.scalars(
        select(Task).where(Task.status == TaskStatus.BLOCKED.value)
    ).all()
    unblocked_ids: list[str] = []
    for candidate in blocked_tasks:
        if not get_unmet_dependencies(db, candidate):
            new_status = (
                TaskStatus.ASSIGNED.value
                if candidate.assigned_employee_id
                else TaskStatus.CREATED.value
            )
            candidate.status = new_status
            unblocked_ids.append(candidate.id)
            record_event(
                db,
                event_type="TASK_UNBLOCKED",
                entity_type="task",
                entity_id=candidate.id,
                actor_id=actor_id,
                details={"new_status": new_status},
            )
    return unblocked_ids


def get_next_eligible_tasks(db: Session) -> list[dict[str, Any]]:
    """Return non-terminal tasks whose dependencies are satisfied."""
    tasks = db.scalars(select(Task).order_by(Task.created_at)).all()
    eligible: list[dict[str, Any]] = []
    for task in tasks:
        if task.status in {TaskStatus.APPROVED.value, TaskStatus.CANCELLED.value}:
            continue
        unmet = get_unmet_dependencies(db, task)
        if not unmet:
            eligible.append(
                {
                    "task_id": task.id,
                    "title": task.title,
                    "assigned_employee_id": task.assigned_employee_id,
                    "status": task.status,
                    "priority": task.priority,
                }
            )
    return eligible


def get_workflow_status(db: Session) -> dict[str, Any]:
    """Compute holistic workflow state across employees, tasks, approvals, and events."""
    employees = db.scalars(select(Employee).order_by(Employee.id)).all()
    tasks = db.scalars(select(Task).order_by(Task.created_at)).all()
    submissions = db.scalars(
        select(Submission).order_by(Submission.submitted_at.desc())
    ).all()
    events = db.scalars(
        select(WorkflowEvent).order_by(WorkflowEvent.created_at.desc()).limit(30)
    ).all()

    status_counts: dict[str, int] = {}
    blocked_tasks: list[dict[str, Any]] = []
    for t in tasks:
        status_counts[t.status] = status_counts.get(t.status, 0) + 1
        unmet = get_unmet_dependencies(db, t)
        if t.status == TaskStatus.BLOCKED.value or unmet:
            blocked_tasks.append(
                {
                    "task_id": t.id,
                    "title": t.title,
                    "assigned_employee_id": t.assigned_employee_id,
                    "unmet_dependencies": unmet,
                }
            )

    pending_approvals = [
        {
            "submission_id": sub.id,
            "task_id": sub.task_id,
            "employee_id": sub.employee_id,
            "version": sub.version,
            "mandatory_passed": sub.mandatory_passed,
            "mandatory_failed": sub.mandatory_failed,
            "submitted_at": sub.submitted_at,
        }
        for sub in submissions
        if sub.validation_status == ValidationStatus.SATISFACTORY.value
        and sub.approval_status == SubmissionApprovalStatus.PENDING.value
    ]

    latest_sub_by_task: dict[str, Submission] = {}
    for sub in submissions:
        if sub.task_id not in latest_sub_by_task:
            latest_sub_by_task[sub.task_id] = sub

    employee_overview: list[dict[str, Any]] = []
    for emp in employees:
        emp_tasks = [t for t in tasks if t.assigned_employee_id == emp.id]
        task_summaries = []
        for t in emp_tasks:
            latest_sub = latest_sub_by_task.get(t.id)
            task_summaries.append(
                {
                    "task_id": t.id,
                    "title": t.title,
                    "status": t.status,
                    "dependencies": t.dependencies or [],
                    "unmet_dependencies": get_unmet_dependencies(db, t),
                    "latest_submission_id": latest_sub.id if latest_sub else None,
                    "latest_version": latest_sub.version if latest_sub else None,
                    "validation_status": latest_sub.validation_status if latest_sub else None,
                    "approval_status": latest_sub.approval_status if latest_sub else None,
                    "mandatory_passed": latest_sub.mandatory_passed if latest_sub else 0,
                    "mandatory_failed": latest_sub.mandatory_failed if latest_sub else 0,
                }
            )
        employee_overview.append(
            {
                "employee_id": emp.id,
                "display_name": emp.display_name,
                "role_or_department": emp.role_or_department,
                "tasks": task_summaries,
            }
        )

    return {
        "total_employees": len(employees),
        "total_tasks": len(tasks),
        "task_status_counts": status_counts,
        "blocked_tasks": blocked_tasks,
        "pending_approvals": pending_approvals,
        "next_eligible_tasks": get_next_eligible_tasks(db),
        "employees": employee_overview,
        "recent_events": [
            {
                "id": evt.id,
                "event_type": evt.event_type,
                "entity_type": evt.entity_type,
                "entity_id": evt.entity_id,
                "actor_id": evt.actor_id,
                "details": evt.details,
                "created_at": evt.created_at,
            }
            for evt in events
        ],
    }
