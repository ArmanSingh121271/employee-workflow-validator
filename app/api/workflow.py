"""Workflow status and progression API endpoints."""

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.services import workflow_service

router = APIRouter(prefix="/api/workflow", tags=["Workflow"])


@router.get("/status")
def get_workflow_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    return workflow_service.get_workflow_status(db)


@router.get("/next-tasks")
def get_next_tasks(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return workflow_service.get_next_eligible_tasks(db)
