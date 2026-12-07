# Employee Workflow Validator

A modular Python platform for orchestrating five employee agents, validating submitted deliverables in an isolated server-side test runner, enforcing mandatory acceptance criteria, and governing manager approvals and task dependencies.

---

## Architecture

```text
+-----------------------+        HTTP/JSON        +---------------------------+
|  Streamlit Dashboard  | ----------------------> |     FastAPI Backend       |
|  (frontend/dashboard) |                         |       (app/main.py)       |
+-----------------------+                         +-------------+-------------+
                                                                |
                        +---------------------------------------+---------------------------------------+
                        |                                       |                                       |
                        v                                       v                                       v
           +------------+------------+            +-------------+-------------+           +-------------+-------------+
           |  Task & Workflow Engine |            |    ValidationService      |           |     ApprovalService       |
           |  (dependencies, audit)  |            |  (orchestration, scoring) |           | (self-approval & RBAC)    |
           +------------+------------+            +-------------+-------------+           +-------------+-------------+
                        |                                       |                                       |
                        v                                       v                                       v
           +------------+---------------------------------------+---------------------------------------+-------------+
           |                              SQLAlchemy ORM + SQLite Database                                            |
           |   employees | projects | tasks | test_cases | submissions | test_execution_results | approvals | events  |
           +----------------------------------------------------+-----------------------------------------------------+
                                                                |
                                                                v
                                                  +-------------+-------------+
                                                  |  Isolated Test Runner     |
                                                  |  subprocess (`python -I`) |
                                                  |  or Docker (`--network=none`) |
                                                  +---------------------------+
```

---

## Folder Structure

```text
employee-workflow-validator/
├── .github/workflows/tests.yml      # GitHub Actions CI (ruff + pytest)
├── app/
│   ├── main.py                      # FastAPI entrypoint, lifespan, exception handlers, /health
│   ├── config.py                    # Pydantic settings loaded from .env
│   ├── api/
│   │   ├── employees.py             # Employee endpoints
│   │   ├── tasks.py                 # Task & test case endpoints
│   │   ├── submissions.py           # Submission & validation endpoints
│   │   ├── approvals.py             # Approve / reject endpoints
│   │   └── workflow.py              # Workflow status & next-tasks endpoints
│   ├── database/
│   │   ├── session.py               # SQLAlchemy engine & SessionLocal
│   │   └── init_db.py               # Schema initialization script
│   ├── models/
│   │   ├── employee.py              # Employee model
│   │   ├── project.py               # Project model
│   │   ├── task.py                  # Task model & TaskStatus enum
│   │   ├── testcase.py              # Configurable TestCase model
│   │   ├── submission.py            # Versioned Submission & TestExecutionResult models
│   │   └── approval.py              # Approval & WorkflowEvent audit models
│   ├── schemas/
│   │   ├── employee_schema.py       # Employee request/response schemas
│   │   ├── task_schema.py           # Task & TestCase schemas
│   │   └── submission_schema.py     # Submission, test result, & approval schemas
│   ├── services/
│   │   ├── exceptions.py            # Typed domain errors mapped to HTTP codes
│   │   ├── task_service.py          # Employee/project/task business logic
│   │   ├── validation_service.py    # Submission versioning & validation orchestration
│   │   ├── approval_service.py      # Reviewer authorization & decision governance
│   │   └── workflow_service.py      # Dependency checks, unblocking, & audit trail
│   └── validators/
│       ├── base_validator.py        # Validator contract & RunnerUnavailableError
│       ├── python_validator.py      # Isolated subprocess / Docker runner launcher
│       └── runner.py                # Standalone stdlib-only sandbox runner
├── frontend/
│   └── dashboard.py                 # Streamlit management dashboard (API client)
├── scripts/
│   └── seed_demo_data.py            # Seeds 5 employees, 5 tasks, and sample validation
├── test_cases/
│   └── sample_task_specs.json       # Configurable acceptance test fixtures
├── tests/                           # Comprehensive pytest suite
├── Dockerfile
├── docker-compose.yml
├── pyproject.toml
├── requirements.txt
└── .env.example
```

---

## Features

- **5 Configurable Employee Agents** (`emp-1` through `emp-5`) with role tracking, assigned tasks, submission history, validation outcomes, approval state, and dependency visibility.
- **Configurable Task & Test Case System**: supports `python_function`, `expected_output`, `data_structure`, `business_rules`, `required_files`, `api_response`, and `error_handling` tests with mandatory/optional flags and per-test timeouts.
- **Independent Isolated Validation**: untrusted submissions never run inside the FastAPI server process; they run in an isolated temp-dir `python -I` subprocess (or `docker run --network=none`) with scrubbed environment variables and AST/import restrictions.
- **Strict Approval & Workflow Governance**:
  - `SATISFACTORY` = every mandatory test passed (`optional` failures are recorded without overriding mandatory pass).
  - `INVALID_CONFIGURATION` when no mandatory tests exist.
  - Fail-closed `503` (`RUNNER_UNAVAILABLE`) if isolation is unavailable or disabled.
  - Prevents approval before validation, approval of failed submissions, self-approval, and duplicate approvals.
  - Preserves every submission version (`v1`, `v2`, ...) and writes immutable `workflow_events`.
  - Automatically unblocks downstream dependent tasks when upstream tasks are `APPROVED`.

---

## Installation (Windows PowerShell)

Run all commands from the repository root (`C:\Project\employee-workflow-validator`):

```powershell
# 1. Create a Python virtual environment
py -3.14 -m venv .venv

# 2. Activate the virtual environment
.\.venv\Scripts\Activate.ps1

# 3. Install dependencies
pip install -r requirements.txt

# 4. Copy environment configuration (optional customization)
Copy-Item .env.example .env
```

---

## Configuration

Settings in `.env` (see `.env.example`):

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./workflow_validator.db` | SQLAlchemy database URL |
| `ISOLATION_MODE` | `subprocess` | `subprocess`, `docker`, or `disabled` (fail-closed) |
| `VALIDATION_DEFAULT_TIMEOUT_SECONDS` | `5` | Default per-test timeout |
| `VALIDATION_MAX_TIMEOUT_SECONDS` | `30` | Maximum allowed per-test timeout |
| `VALIDATION_MAX_MEMORY_MB` | `256` | Memory cap for POSIX/Docker runner |
| `AUTHORIZED_REVIEWERS` | `manager-1,pm-lead,reviewer-1` | Comma-separated reviewer IDs allowed to approve/reject |
| `API_BASE_URL` | `http://127.0.0.1:8000` | Backend URL used by the Streamlit dashboard |

---

## Database Initialization & Demo Data

```powershell
# 5. Initialize database tables
python -m app.database.init_db

# 6. Seed 5 demo employees, 5 tasks (with dependencies), and a validated sample submission
python -m scripts.seed_demo_data
```

---

## Running the Backend

```powershell
# 7. Start the FastAPI server
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Open Swagger API documentation at:
- http://127.0.0.1:8000/docs

---

## Running the Management Dashboard

In a second PowerShell terminal (with `.venv` activated):

```powershell
# 8. Start the Streamlit dashboard
streamlit run frontend/dashboard.py
```

Open the dashboard at:
- http://localhost:8501

---

## Running Tests & Linting

```powershell
# 9. Run Ruff lint checks
ruff check app frontend scripts tests

# 10. Run the full pytest suite
pytest
```

---

## Running with Docker Compose

```powershell
docker compose up --build
```

- FastAPI API: http://localhost:8000/docs
- Streamlit Dashboard: http://localhost:8501

---

## API Endpoint Reference

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Service health and isolation mode |
| `GET` | `/api/employees` | List all employees with tasks & submission summaries |
| `GET` | `/api/employees/{employee_id}` | Get single employee details |
| `POST` | `/api/employees` | Create an employee |
| `GET` | `/api/tasks` | List all tasks and configured test cases |
| `GET` | `/api/tasks/{task_id}` | Get task details |
| `POST` | `/api/tasks` | Create a task with acceptance test cases |
| `PATCH` | `/api/tasks/{task_id}` | Update/assign task or transition status |
| `POST` | `/api/tasks/{task_id}/submissions` | Submit a deliverable (auto-increments version) |
| `GET` | `/api/tasks/{task_id}/submissions` | List versioned submissions for a task |
| `GET` | `/api/submissions/{submission_id}` | Get submission details & results |
| `POST` | `/api/submissions/{submission_id}/validate` | Run isolated server-side validation |
| `GET` | `/api/submissions/{submission_id}/results` | Get per-test execution results |
| `POST` | `/api/submissions/{submission_id}/approve` | Approve a `SATISFACTORY` submission |
| `POST` | `/api/submissions/{submission_id}/reject` | Reject a submission with reason |
| `GET` | `/api/workflow/status` | Full workflow summary, blocked tasks, pending approvals, audit events |
| `GET` | `/api/workflow/next-tasks` | List tasks whose dependencies are satisfied |

### Example API Requests & Responses

**Submit a Deliverable**

```http
POST /api/tasks/task-1/submissions
Content-Type: application/json

{
  "employee_id": "emp-1",
  "artifact_type": "python_code",
  "artifact_reference": "payroll_v1.py",
  "content": "def compute_net_pay(gross, tax_rate):\n    if gross < 0:\n        raise ValueError('invalid')\n    return round(gross * (1 - tax_rate), 2)\n"
}
```

Response (`201 Created`):

```json
{
  "id": "sub-a1b2c3d4e5f6",
  "task_id": "task-1",
  "employee_id": "emp-1",
  "version": 1,
  "artifact_type": "python_code",
  "artifact_reference": "payroll_v1.py",
  "validation_status": "PENDING",
  "approval_status": "PENDING",
  "mandatory_passed": 0,
  "mandatory_failed": 0
}
```

**Validate Submission**

```http
POST /api/submissions/sub-a1b2c3d4e5f6/validate
```

Response (`200 OK`):

```json
{
  "id": "sub-a1b2c3d4e5f6",
  "validation_status": "SATISFACTORY",
  "mandatory_passed": 2,
  "mandatory_failed": 0,
  "optional_passed": 1,
  "optional_failed": 0
}
```

**Approve Submission**

```http
POST /api/submissions/sub-a1b2c3d4e5f6/approve
Content-Type: application/json

{
  "reviewer_id": "manager-1",
  "reason": "All mandatory acceptance tests verified."
}
```

---

## Test Validation & Approval Logic

- **Mandatory vs Optional**: A submission is `SATISFACTORY` only when every enabled mandatory test returns `PASS`. Any mandatory `FAIL`, `ERROR`, or `TIMEOUT` marks it `UNSATISFACTORY`. Optional test failures are logged in `optional_failed` without blocking `SATISFACTORY`.
- **Missing Tests**: Tasks with zero enabled mandatory tests produce `INVALID_CONFIGURATION` and cannot be approved.
- **State Machine**: `CREATED` -> `ASSIGNED` / `BLOCKED` -> `SUBMITTED` -> `VALIDATING` -> `SATISFACTORY` / `UNSATISFACTORY` -> `APPROVED`.
- **Resubmission**: Rejected or `UNSATISFACTORY` tasks accept new versions (`v2`, `v3`, ...) while preserving full prior history.

---

## Security Considerations

- **Out-of-process execution**: Submitted code is never executed inside the FastAPI process.
- **Local development (`ISOLATION_MODE=subprocess`)**: Runs `python -I` in a fresh temporary directory with scrubbed environment variables (no secrets/`DATABASE_URL`), AST/import blocking (`os`, `subprocess`, `socket`, `open`, `eval`, `exec`), and wall-clock timeouts. On Windows, OS-level `resource.setrlimit` memory caps are unavailable; use Linux/Docker for strict cgroup limits.
- **Production (`ISOLATION_MODE=docker`)**: Launches ephemeral `--network=none --read-only --memory=256m --cpus=1 --pids-limit=64` containers.
- **Fail-Closed**: If the configured runner is disabled or unavailable, validation refuses to fall back to unsafe in-process execution and returns HTTP `503`.

---

## Troubleshooting

- **Dashboard cannot connect to API**: Ensure Uvicorn is running on `http://127.0.0.1:8000` and `API_BASE_URL` matches.
- **503 Service Unavailable during validation**: Check `ISOLATION_MODE` in `.env` (`subprocess` for local dev, or verify Docker daemon is running for `docker` mode).
- **403 Forbidden on approval**: Verify `reviewer_id` is listed in `AUTHORIZED_REVIEWERS` and is not the same as the submitting `employee_id`.

---

## GitHub Actions Workflow

[`.github/workflows/tests.yml`](.github/workflows/tests.yml) automatically runs on every push and pull request to `main`, executing `ruff check` and `pytest` on Python 3.12 and failing the build on any lint or test error.
