"""Task and test-case management API endpoints."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models.task import Task
from app.schemas.task_schema import TaskCreate, TaskResponse, TaskUpdate, TestCaseResponse
from app.services import task_service

router = APIRouter(prefix="/api/tasks", tags=["Tasks"])


def _to_task_response(task: Task) -> TaskResponse:
    return TaskResponse(
        id=task.id,
        project_id=task.project_id,
        title=task.title,
        description=task.description,
        assigned_employee_id=task.assigned_employee_id,
        priority=task.priority,
        status=task.status,
        acceptance_criteria=task.acceptance_criteria,
        dependencies=task.dependencies or [],
        deadline=task.deadline,
        created_at=task.created_at,
        updated_at=task.updated_at,
        test_cases=[TestCaseResponse.model_validate(tc) for tc in task.test_cases],
        submission_count=len(task.submissions),
    )


@router.get("", response_model=list[TaskResponse])
def list_tasks(db: Session = Depends(get_db)) -> list[TaskResponse]:
    tasks = task_service.list_tasks(db)
    return [_to_task_response(t) for t in tasks]


@router.get("/{task_id}", response_model=TaskResponse)
def get_task(task_id: str, db: Session = Depends(get_db)) -> TaskResponse:
    task = task_service.get_task(db, task_id)
    return _to_task_response(task)


@router.post("", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task(payload: TaskCreate, db: Session = Depends(get_db)) -> TaskResponse:
    task = task_service.create_task(
        db,
        task_id=payload.id,
        project_id=payload.project_id,
        title=payload.title,
        description=payload.description,
        assigned_employee_id=payload.assigned_employee_id,
        priority=payload.priority.value,
        acceptance_criteria=payload.acceptance_criteria,
        dependencies=payload.dependencies,
        deadline=payload.deadline,
        test_cases=[tc.model_dump(mode="json") for tc in payload.test_cases],
    )
    return _to_task_response(task)


@router.patch("/{task_id}", response_model=TaskResponse)
def update_task(
    task_id: str, payload: TaskUpdate, db: Session = Depends(get_db)
) -> TaskResponse:
    fields_set = payload.model_fields_set
    task = task_service.update_task(
        db,
        task_id,
        title=payload.title,
        description=payload.description,
        assigned_employee_id=payload.assigned_employee_id,
        assignment_provided="assigned_employee_id" in fields_set,
        priority=payload.priority.value if payload.priority is not None else None,
        status=payload.status.value if payload.status is not None else None,
        acceptance_criteria=payload.acceptance_criteria,
        dependencies=payload.dependencies,
        deadline=payload.deadline,
    )
    return _to_task_response(task)
