"""Idempotent database seeding script creating 5 demo employees, tasks, and sample validation data."""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.init_db import init_db
from app.database.session import SessionLocal
from app.models.employee import Employee
from app.models.submission import Submission
from app.models.task import Task
from app.services import task_service, validation_service

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "test_cases" / "sample_task_specs.json"


def seed_demo_data(db: Session) -> dict[str, int]:
    """Populate demo project, 5 employees, 5 tasks, and 1 validated pending-approval submission."""
    spec = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))

    proj = spec["project"]
    task_service.ensure_project(
        db,
        project_id=proj["id"],
        name=proj["name"],
        description=proj["description"],
        owner_id=proj["owner_id"],
    )
    db.commit()

    created_employees = 0
    for emp_data in spec["employees"]:
        if db.get(Employee, emp_data["id"]) is None:
            task_service.create_employee(
                db,
                employee_id=emp_data["id"],
                display_name=emp_data["display_name"],
                role_or_department=emp_data["role_or_department"],
            )
            created_employees += 1

    created_tasks = 0
    for task_data in spec["tasks"]:
        if db.get(Task, task_data["id"]) is None:
            task_service.create_task(
                db,
                task_id=task_data["id"],
                project_id=proj["id"],
                title=task_data["title"],
                description=task_data["description"],
                assigned_employee_id=task_data["assigned_employee_id"],
                priority=task_data["priority"],
                acceptance_criteria=task_data["acceptance_criteria"],
                dependencies=task_data["dependencies"],
                deadline=None,
                test_cases=task_data["test_cases"],
            )
            created_tasks += 1

    # Seed one validated satisfactory submission on task-1 so pending approval is immediately visible.
    existing_t1_subs = db.scalars(select(Submission).where(Submission.task_id == "task-1")).all()
    if not existing_t1_subs and db.get(Task, "task-1") is not None:
        sample_code = (
            "def compute_net_pay(gross, tax_rate):\n"
            "    if gross < 0:\n"
            "        raise ValueError('gross must be non-negative')\n"
            "    return round(gross * (1.0 - tax_rate), 2)\n"
        )
        sub = validation_service.create_submission(
            db,
            task_id="task-1",
            employee_id="emp-1",
            artifact_type="python_code",
            artifact_reference="payroll_calc_v1.py",
            content=sample_code,
            notes="Initial payroll calculator implementation",
        )
        validation_service.validate_submission(db, sub.id)

    return {"employees_created": created_employees, "tasks_created": created_tasks}


def main() -> None:
    init_db()
    with SessionLocal() as db:
        summary = seed_demo_data(db)
    print(f"Demo data ready: {summary}")


if __name__ == "__main__":
    main()
