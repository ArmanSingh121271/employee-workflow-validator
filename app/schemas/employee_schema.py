"""Pydantic schemas for Employee requests and responses."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class EmployeeCreate(BaseModel):
    id: str | None = Field(default=None, max_length=64, description="Optional custom employee ID")
    display_name: str = Field(min_length=1, max_length=120)
    role_or_department: str = Field(min_length=1, max_length=120)


class EmployeeSubmissionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    task_id: str
    version: int
    artifact_reference: str
    validation_status: str
    approval_status: str
    mandatory_passed: int
    mandatory_failed: int
    submitted_at: datetime


class EmployeeTaskSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    status: str
    priority: str
    dependencies: list[str]


class EmployeeResponse(BaseModel):
    id: str
    display_name: str
    role_or_department: str
    is_active: bool
    created_at: datetime
    updated_at: datetime
    assigned_tasks: list[EmployeeTaskSummary] = Field(default_factory=list)
    submission_history: list[EmployeeSubmissionSummary] = Field(default_factory=list)
    latest_validation_status: str | None = None
    latest_approval_status: str | None = None
    dependencies: list[str] = Field(default_factory=list)
