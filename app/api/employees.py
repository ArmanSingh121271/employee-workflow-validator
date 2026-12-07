"""Employee management API endpoints."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.employee import Employee
from app.schemas.employee_schema import (
    EmployeeCreate,
    EmployeeResponse,
    EmployeeSubmissionSummary,
    EmployeeTaskSummary,
)
from app.services import task_service

router = APIRouter(prefix="/api/employees", tags=["Employees"])


def _to_employee_response(emp: Employee) -> EmployeeResponse:
    sorted_subs = sorted(emp.submissions, key=lambda s: s.submitted_at, reverse=True)
    latest_sub = sorted_subs[0] if sorted_subs else None
    all_deps: list[str] = []
    for task in emp.tasks:
        for dep in task.dependencies or []:
            if dep not in all_deps:
                all_deps.append(dep)

    return EmployeeResponse(
        id=emp.id,
        display_name=emp.display_name,
        role_or_department=emp.role_or_department,
        is_active=emp.is_active,
        created_at=emp.created_at,
        updated_at=emp.updated_at,
        assigned_tasks=[EmployeeTaskSummary.model_validate(t) for t in emp.tasks],
        submission_history=[EmployeeSubmissionSummary.model_validate(s) for s in sorted_subs],
        latest_validation_status=latest_sub.validation_status if latest_sub else None,
        latest_approval_status=latest_sub.approval_status if latest_sub else None,
        dependencies=all_deps,
    )


@router.get("", response_model=list[EmployeeResponse])
def list_employees(db: Session = Depends(get_db)) -> list[EmployeeResponse]:
    employees = task_service.list_employees(db)
    return [_to_employee_response(emp) for emp in employees]


@router.get("/{employee_id}", response_model=EmployeeResponse)
def get_employee(employee_id: str, db: Session = Depends(get_db)) -> EmployeeResponse:
    employee = task_service.get_employee(db, employee_id)
    return _to_employee_response(employee)


@router.post("", response_model=EmployeeResponse, status_code=status.HTTP_201_CREATED)
def create_employee(payload: EmployeeCreate, db: Session = Depends(get_db)) -> EmployeeResponse:
    employee = task_service.create_employee(
        db,
        employee_id=payload.id,
        display_name=payload.display_name,
        role_or_department=payload.role_or_department,
    )
    return _to_employee_response(task_service.get_employee(db, employee.id))
