"""Pydantic schemas for Task and TestCase management."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.task import TaskPriority, TaskStatus
from app.models.testcase import TestType


class TestCaseCreate(BaseModel):
    id: str | None = Field(default=None, max_length=64)
    name: str = Field(min_length=1, max_length=160)
    description: str = ""
    test_type: TestType
    input_data: dict[str, Any] | list[Any] | None = None
    expected_result: Any = None
    is_mandatory: bool = True
    timeout_seconds: int = Field(default=5, ge=1, le=30)
    enabled: bool = True


class TestCaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    task_id: str
    name: str
    description: str
    test_type: str
    input_data: dict[str, Any] | list[Any] | None
    expected_result: Any
    is_mandatory: bool
    timeout_seconds: int
    enabled: bool
    created_at: datetime


class TaskCreate(BaseModel):
    id: str | None = Field(default=None, max_length=64)
    project_id: str = Field(default="proj-default", min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    assigned_employee_id: str | None = Field(default=None, max_length=64)
    priority: TaskPriority = TaskPriority.MEDIUM
    acceptance_criteria: str = ""
    dependencies: list[str] = Field(default_factory=list)
    deadline: datetime | None = None
    test_cases: list[TestCaseCreate] = Field(default_factory=list)


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    assigned_employee_id: str | None = Field(default=None, max_length=64)
    priority: TaskPriority | None = None
    status: TaskStatus | None = None
    acceptance_criteria: str | None = None
    dependencies: list[str] | None = None
    deadline: datetime | None = None


class TaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    title: str
    description: str
    assigned_employee_id: str | None
    priority: str
    status: str
    acceptance_criteria: str
    dependencies: list[str]
    deadline: datetime | None
    created_at: datetime
    updated_at: datetime
    test_cases: list[TestCaseResponse] = Field(default_factory=list)
    submission_count: int = 0
