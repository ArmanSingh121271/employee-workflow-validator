"""Pydantic schemas for Submissions, Validation Results, and Approvals."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SubmissionCreate(BaseModel):
    employee_id: str = Field(min_length=1, max_length=64)
    artifact_type: Literal["python_code", "json_payload", "file_bundle"] = "python_code"
    artifact_reference: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1)
    notes: str = ""


class TestExecutionResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    submission_id: str
    test_case_id: str
    test_name: str
    is_mandatory: bool
    status: str
    actual_output: str
    error_message: str
    stdout: str
    stderr: str
    execution_time_ms: float
    executed_at: datetime


class ApprovalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    submission_id: str
    task_id: str
    reviewer_id: str
    decision: str
    reason: str
    decided_at: datetime


class SubmissionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    task_id: str
    employee_id: str
    version: int
    artifact_type: str
    artifact_reference: str
    notes: str
    validation_status: str
    approval_status: str
    mandatory_passed: int
    mandatory_failed: int
    optional_passed: int
    optional_failed: int
    failure_details: str
    submitted_at: datetime
    validated_at: datetime | None
    test_results: list[TestExecutionResultResponse] = Field(default_factory=list)
    approval: ApprovalResponse | None = None


class ApprovalActionRequest(BaseModel):
    reviewer_id: str = Field(min_length=1, max_length=64)
    reason: str = Field(default="", max_length=1000)


class RejectionActionRequest(BaseModel):
    reviewer_id: str = Field(min_length=1, max_length=64)
    reason: str = Field(min_length=1, max_length=1000)
