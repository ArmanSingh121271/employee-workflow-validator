"""Export all ORM models for metadata registration and clean imports."""

from app.models.approval import Approval, WorkflowEvent
from app.models.employee import Employee
from app.models.project import Project
from app.models.submission import (
    Submission,
    SubmissionApprovalStatus,
    TestExecutionResult,
    TestOutcome,
    ValidationStatus,
)
from app.models.task import Task, TaskPriority, TaskStatus
from app.models.testcase import TestCase, TestType

__all__ = [
    "Approval",
    "Employee",
    "Project",
    "Submission",
    "SubmissionApprovalStatus",
    "Task",
    "TaskPriority",
    "TaskStatus",
    "TestCase",
    "TestExecutionResult",
    "TestOutcome",
    "TestType",
    "ValidationStatus",
    "WorkflowEvent",
]
