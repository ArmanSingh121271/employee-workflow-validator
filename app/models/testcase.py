"""TestCase ORM model and supported test types."""

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class TestType(str, Enum):
    EXPECTED_OUTPUT = "expected_output"
    DATA_STRUCTURE = "data_structure"
    BUSINESS_RULES = "business_rules"
    REQUIRED_FILES = "required_files"
    API_RESPONSE = "api_response"
    PYTHON_FUNCTION = "python_function"
    ERROR_HANDLING = "error_handling"


class TestCase(Base):
    """Configurable acceptance test associated with a task."""

    __tablename__ = "test_cases"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    task_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    test_type: Mapped[str] = mapped_column(String(40), nullable=False)
    input_data: Mapped[dict[str, Any] | list[Any] | None] = mapped_column(JSON, nullable=True)
    expected_result: Mapped[Any] = mapped_column(JSON, nullable=True)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    task = relationship("Task", back_populates="test_cases")
