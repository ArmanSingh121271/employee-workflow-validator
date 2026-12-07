"""Submission and TestExecutionResult ORM models."""

from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ValidationStatus(str, Enum):
    PENDING = "PENDING"
    VALIDATING = "VALIDATING"
    SATISFACTORY = "SATISFACTORY"
    UNSATISFACTORY = "UNSATISFACTORY"
    INVALID_CONFIGURATION = "INVALID_CONFIGURATION"
    RUNNER_UNAVAILABLE = "RUNNER_UNAVAILABLE"


class SubmissionApprovalStatus(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class TestOutcome(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    ERROR = "ERROR"
    TIMEOUT = "TIMEOUT"


class Submission(Base):
    """Versioned deliverable submitted by an employee for a task."""

    __tablename__ = "submissions"
    __table_args__ = (
        UniqueConstraint("task_id", "version", name="uq_submission_task_version"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    task_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    artifact_type: Mapped[str] = mapped_column(String(40), default="python_code", nullable=False)
    artifact_reference: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)

    validation_status: Mapped[str] = mapped_column(
        String(32), default=ValidationStatus.PENDING.value, nullable=False, index=True
    )
    approval_status: Mapped[str] = mapped_column(
        String(32), default=SubmissionApprovalStatus.PENDING.value, nullable=False, index=True
    )
    mandatory_passed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    mandatory_failed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    optional_passed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    optional_failed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failure_details: Mapped[str] = mapped_column(Text, default="", nullable=False)

    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    task = relationship("Task", back_populates="submissions")
    employee = relationship("Employee", back_populates="submissions")
    test_results = relationship(
        "TestExecutionResult", back_populates="submission", cascade="all, delete-orphan"
    )
    approval = relationship(
        "Approval", back_populates="submission", uselist=False, cascade="all, delete-orphan"
    )


class TestExecutionResult(Base):
    """Per-test-case execution outcome for a specific submission."""

    __tablename__ = "test_execution_results"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    submission_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("submissions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    test_case_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("test_cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    test_name: Mapped[str] = mapped_column(String(160), nullable=False)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    actual_output: Mapped[str] = mapped_column(Text, default="", nullable=False)
    error_message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    stdout: Mapped[str] = mapped_column(Text, default="", nullable=False)
    stderr: Mapped[str] = mapped_column(Text, default="", nullable=False)
    execution_time_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    submission = relationship("Submission", back_populates="test_results")
