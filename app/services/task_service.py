"""Employee, Project, Task, and TestCase management services."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.employee import Employee
from app.models.project import Project
from app.models.submission import Submission
from app.models.task import Task, TaskStatus
from app.models.testcase import TestCase, TestType
from app.services.exceptions import ConflictError, NotFoundError, ValidationRuleError
from app.services.workflow_service import get_unmet_dependencies, record_event


def create_employee(
    db: Session,
    *,
    employee_id: str | None,
    display_name: str,
    role_or_department: str,
) -> Employee:
    emp_id = employee_id.strip() if employee_id else f"emp-{uuid.uuid4().hex[:8]}"
    existing = db.get(Employee, emp_id)
    if existing is not None:
        raise ConflictError(f"Employee '{emp_id}' already exists")

    employee = Employee(
        id=emp_id,
        display_name=display_name.strip(),
        role_or_department=role_or_department.strip(),
        is_active=True,
    )
    db.add(employee)
    record_event(
        db,
        event_type="EMPLOYEE_CREATED",
        entity_type="employee",
        entity_id=employee.id,
        actor_id="system",
        details={"display_name": employee.display_name, "role": employee.role_or_department},
    )
    db.commit()
    db.refresh(employee)
    return employee


def list_employees(db: Session) -> list[Employee]:
    return list(
        db.scalars(
            select(Employee)
            .options(selectinload(Employee.tasks), selectinload(Employee.submissions))
            .order_by(Employee.id)
        ).all()
    )


def get_employee(db: Session, employee_id: str) -> Employee:
    employee = db.scalar(
        select(Employee)
        .options(selectinload(Employee.tasks), selectinload(Employee.submissions))
        .where(Employee.id == employee_id)
    )
    if employee is None:
        raise NotFoundError(f"Employee '{employee_id}' not found")
    return employee


def ensure_project(
    db: Session,
    *,
    project_id: str,
    name: str = "Default Workflow Project",
    description: str = "Managed workflow validation project",
    owner_id: str = "manager-1",
) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        project = Project(
            id=project_id,
            name=name,
            description=description,
            owner_id=owner_id,
        )
        db.add(project)
        db.flush()
    return project


def create_task(
    db: Session,
    *,
    task_id: str | None,
    project_id: str,
    title: str,
    description: str,
    assigned_employee_id: str | None,
    priority: str,
    acceptance_criteria: str,
    dependencies: list[str],
    deadline: datetime | None,
    test_cases: list[dict[str, Any]],
    actor_id: str = "manager-1",
) -> Task:
    tid = task_id.strip() if task_id else f"task-{uuid.uuid4().hex[:8]}"
    if db.get(Task, tid) is not None:
        raise ConflictError(f"Task '{tid}' already exists")

    ensure_project(db, project_id=project_id, owner_id=actor_id)

    if assigned_employee_id is not None:
        emp = db.get(Employee, assigned_employee_id)
        if emp is None:
            raise NotFoundError(f"Assigned employee '{assigned_employee_id}' not found")

    if tid in dependencies:
        raise ValidationRuleError("A task cannot depend on itself")

    for dep_id in dependencies:
        if db.get(Task, dep_id) is None:
            raise NotFoundError(f"Dependency task '{dep_id}' not found")

    task = Task(
        id=tid,
        project_id=project_id,
        title=title.strip(),
        description=description,
        assigned_employee_id=assigned_employee_id,
        priority=priority,
        status=TaskStatus.CREATED.value,
        acceptance_criteria=acceptance_criteria,
        dependencies=dependencies,
        deadline=deadline,
    )
    db.add(task)
    db.flush()

    unmet = get_unmet_dependencies(db, task)
    if unmet:
        task.status = TaskStatus.BLOCKED.value
    elif assigned_employee_id is not None:
        task.status = TaskStatus.ASSIGNED.value
    else:
        task.status = TaskStatus.CREATED.value

    valid_types = {t.value for t in TestType}
    for idx, tc_data in enumerate(test_cases, start=1):
        test_type = tc_data["test_type"]
        if test_type not in valid_types:
            raise ValidationRuleError(f"Unsupported test_type '{test_type}'")
        tc_id = tc_data.get("id") or f"tc-{tid}-{idx}-{uuid.uuid4().hex[:4]}"
        tc = TestCase(
            id=tc_id,
            task_id=tid,
            name=tc_data["name"],
            description=tc_data.get("description", ""),
            test_type=test_type,
            input_data=tc_data.get("input_data"),
            expected_result=tc_data.get("expected_result"),
            is_mandatory=bool(tc_data.get("is_mandatory", True)),
            timeout_seconds=int(tc_data.get("timeout_seconds", 5)),
            enabled=bool(tc_data.get("enabled", True)),
        )
        db.add(tc)

    record_event(
        db,
        event_type="TASK_CREATED",
        entity_type="task",
        entity_id=tid,
        actor_id=actor_id,
        details={
            "title": task.title,
            "assigned_employee_id": assigned_employee_id,
            "status": task.status,
            "test_case_count": len(test_cases),
        },
    )
    db.commit()
    return get_task(db, tid)


def list_tasks(db: Session) -> list[Task]:
    return list(
        db.scalars(
            select(Task)
            .options(selectinload(Task.test_cases), selectinload(Task.submissions))
            .order_by(Task.created_at)
        ).all()
    )


def get_task(db: Session, task_id: str) -> Task:
    task = db.scalar(
        select(Task)
        .options(
            selectinload(Task.test_cases),
            selectinload(Task.submissions).selectinload(Submission.test_results),
        )
        .where(Task.id == task_id)
    )
    if task is None:
        raise NotFoundError(f"Task '{task_id}' not found")
    return task


def update_task(
    db: Session,
    task_id: str,
    *,
    title: str | None = None,
    description: str | None = None,
    assigned_employee_id: str | None = None,
    assignment_provided: bool = False,
    priority: str | None = None,
    status: str | None = None,
    acceptance_criteria: str | None = None,
    dependencies: list[str] | None = None,
    deadline: datetime | None = None,
    actor_id: str = "manager-1",
) -> Task:
    task = get_task(db, task_id)

    if task.status == TaskStatus.APPROVED.value and status not in {None, TaskStatus.APPROVED.value}:
        raise ConflictError("Approved tasks cannot transition to another status")

    if title is not None:
        task.title = title.strip()
    if description is not None:
        task.description = description
    if priority is not None:
        task.priority = priority
    if acceptance_criteria is not None:
        task.acceptance_criteria = acceptance_criteria
    if deadline is not None:
        task.deadline = deadline

    if dependencies is not None:
        if task.id in dependencies:
            raise ValidationRuleError("A task cannot depend on itself")
        for dep_id in dependencies:
            if db.get(Task, dep_id) is None:
                raise NotFoundError(f"Dependency task '{dep_id}' not found")
        task.dependencies = dependencies

    if assignment_provided:
        if assigned_employee_id is not None and db.get(Employee, assigned_employee_id) is None:
            raise NotFoundError(f"Employee '{assigned_employee_id}' not found")
        task.assigned_employee_id = assigned_employee_id
        if task.status == TaskStatus.CREATED.value and assigned_employee_id is not None:
            if get_unmet_dependencies(db, task):
                task.status = TaskStatus.BLOCKED.value
            else:
                task.status = TaskStatus.ASSIGNED.value

    if status is not None:
        if status == TaskStatus.APPROVED.value:
            raise ConflictError("Tasks can only become APPROVED via submission approval")
        if status in {TaskStatus.IN_PROGRESS.value, TaskStatus.SUBMITTED.value}:
            unmet = get_unmet_dependencies(db, task)
            if unmet:
                raise ConflictError(
                    f"Task cannot start while dependencies are unapproved: {', '.join(unmet)}"
                )
        task.status = status

    record_event(
        db,
        event_type="TASK_UPDATED",
        entity_type="task",
        entity_id=task.id,
        actor_id=actor_id,
        details={
            "status": task.status,
            "assigned_employee_id": task.assigned_employee_id,
        },
    )
    db.commit()
    return get_task(db, task.id)
