"""FastAPI application entrypoint for Employee Workflow Validator."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api import approvals, employees, submissions, tasks, workflow
from app.config import get_settings
from app.database.init_db import init_db
from app.services.exceptions import DomainError

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description=(
        "Server-side deliverable validation, approval governance, and workflow "
        "orchestration platform for five employee agents."
    ),
    lifespan=lifespan,
)


@app.exception_handler(DomainError)
async def domain_error_handler(_request: Request, exc: DomainError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, _exc: Exception) -> JSONResponse:
    # Never expose internal stack traces, secrets, or server paths to API callers.
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


app.include_router(employees.router)
app.include_router(tasks.router)
app.include_router(submissions.router)
app.include_router(approvals.router)
app.include_router(workflow.router)


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    return {
        "status": "ok",
        "service": settings.app_name,
        "isolation_mode": settings.isolation_mode,
    }
