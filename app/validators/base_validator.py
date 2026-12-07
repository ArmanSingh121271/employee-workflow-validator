"""Base abstractions for isolated deliverable validators."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


class RunnerUnavailableError(RuntimeError):
    """Raised when the configured secure test runner cannot be started (fail-closed)."""


@dataclass(slots=True)
class TestCaseSpec:
    """Normalized test case specification passed to a validator."""

    id: str
    name: str
    test_type: str
    is_mandatory: bool
    timeout_seconds: int
    input_data: dict[str, Any] | list[Any] | None = None
    expected_result: Any = None


@dataclass(slots=True)
class SingleTestResult:
    """Result produced by executing one test case against a submission."""

    test_case_id: str
    test_name: str
    is_mandatory: bool
    status: str  # PASS, FAIL, ERROR, TIMEOUT
    actual_output: str = ""
    error_message: str = ""
    stdout: str = ""
    stderr: str = ""
    execution_time_ms: float = 0.0


@dataclass(slots=True)
class ValidationExecutionContext:
    """Input bundle for validating a single submission."""

    submission_id: str
    task_id: str
    artifact_type: str
    artifact_reference: str
    content: str
    test_cases: list[TestCaseSpec] = field(default_factory=list)


class BaseValidator(ABC):
    """Abstract interface for server-side submission validators."""

    @abstractmethod
    def validate(self, context: ValidationExecutionContext) -> list[SingleTestResult]:
        """Execute all configured test cases in isolation and return per-test results."""
