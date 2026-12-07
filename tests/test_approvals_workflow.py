"""Tests for approvals, self-approval blocks, dependencies, versioning, and transactions."""

from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.services import validation_service


def _setup_task(
    client: TestClient,
    task_id: str,
    employee_id: str,
    dependencies: list[str] | None = None,
) -> dict:
    resp = client.post(
        "/api/tasks",
        json={
            "id": task_id,
            "title": f"Task {task_id}",
            "assigned_employee_id": employee_id,
            "dependencies": dependencies or [],
            "test_cases": [
                {
                    "name": "Compute square",
                    "test_type": "python_function",
                    "input_data": {"function": "square", "args": [4]},
                    "expected_result": 16,
                    "is_mandatory": True,
                }
            ],
        },
    )
    assert resp.status_code == 201
    return resp.json()


def test_approval_rules_self_approval_duplicate_and_resubmission_history(
    client: TestClient, five_employees: list[dict]
) -> None:
    _setup_task(client, "task-gov", "emp-1")

    # v1 fails validation
    v1 = client.post(
        "/api/tasks/task-gov/submissions",
        json={
            "employee_id": "emp-1",
            "artifact_type": "python_code",
            "artifact_reference": "square_v1.py",
            "content": "def square(x):\n    return x + 1\n",
        },
    ).json()

    # Approval before validation -> 409
    pre_approve = client.post(
        f"/api/submissions/{v1['id']}/approve",
        json={"reviewer_id": "manager-1", "reason": "Premature"},
    )
    assert pre_approve.status_code == 409

    # Validate v1 -> UNSATISFACTORY
    v1_val = client.post(f"/api/submissions/{v1['id']}/validate").json()
    assert v1_val["validation_status"] == "UNSATISFACTORY"

    # Approval after failed validation -> 409
    fail_approve = client.post(
        f"/api/submissions/{v1['id']}/approve",
        json={"reviewer_id": "manager-1", "reason": "Override attempt"},
    )
    assert fail_approve.status_code == 409

    # v2 succeeds validation
    v2 = client.post(
        "/api/tasks/task-gov/submissions",
        json={
            "employee_id": "emp-1",
            "artifact_type": "python_code",
            "artifact_reference": "square_v2.py",
            "content": "def square(x):\n    return x * x\n",
        },
    ).json()
    assert v2["version"] == 2

    v2_val = client.post(f"/api/submissions/{v2['id']}/validate").json()
    assert v2_val["validation_status"] == "SATISFACTORY"

    # Employee attempting self-approval -> 403
    self_approve = client.post(
        f"/api/submissions/{v2['id']}/approve",
        json={"reviewer_id": "emp-1", "reason": "Self approve"},
    )
    assert self_approve.status_code == 403

    # Unauthorized reviewer -> 403
    unauth_approve = client.post(
        f"/api/submissions/{v2['id']}/approve",
        json={"reviewer_id": "random-user", "reason": "Unauth"},
    )
    assert unauth_approve.status_code == 403

    # Authorized approval -> 200
    ok_approve = client.post(
        f"/api/submissions/{v2['id']}/approve",
        json={"reviewer_id": "manager-1", "reason": "All mandatory tests passed"},
    )
    assert ok_approve.status_code == 200
    assert ok_approve.json()["decision"] == "APPROVED"

    # Duplicate approval -> 409
    dup_approve = client.post(
        f"/api/submissions/{v2['id']}/approve",
        json={"reviewer_id": "pm-lead", "reason": "Duplicate"},
    )
    assert dup_approve.status_code == 409

    # Submission history preserved (both v1 and v2 exist)
    history = client.get("/api/tasks/task-gov/submissions").json()
    assert [h["version"] for h in history] == [1, 2]
    assert history[0]["validation_status"] == "UNSATISFACTORY"
    assert history[1]["validation_status"] == "SATISFACTORY"
    assert history[1]["approval_status"] == "APPROVED"


def test_rejection_allows_resubmission_and_dependency_enforcement(
    client: TestClient, five_employees: list[dict]
) -> None:
    _setup_task(client, "task-up", "emp-1")
    downstream = _setup_task(client, "task-down", "emp-2", dependencies=["task-up"])
    assert downstream["status"] == "BLOCKED"

    # Downstream employee cannot start or submit while upstream is unapproved
    blocked_patch = client.patch("/api/tasks/task-down", json={"status": "IN_PROGRESS"})
    assert blocked_patch.status_code == 409

    blocked_sub = client.post(
        "/api/tasks/task-down/submissions",
        json={
            "employee_id": "emp-2",
            "artifact_type": "python_code",
            "artifact_reference": "early.py",
            "content": "def square(x):\n    return x * x\n",
        },
    )
    assert blocked_sub.status_code == 409

    # Upstream v1 passes tests, manager rejects with reason -> employee submits v2
    up_v1 = client.post(
        "/api/tasks/task-up/submissions",
        json={
            "employee_id": "emp-1",
            "artifact_type": "python_code",
            "artifact_reference": "up_v1.py",
            "content": "def square(x):\n    return x * x\n",
        },
    ).json()
    client.post(f"/api/submissions/{up_v1['id']}/validate")

    rej = client.post(
        f"/api/submissions/{up_v1['id']}/reject",
        json={"reviewer_id": "manager-1", "reason": "Add docstring before release"},
    )
    assert rej.status_code == 200
    assert rej.json()["decision"] == "REJECTED"

    # Upstream v2 submitted, validated, approved -> unblocks task-down
    up_v2 = client.post(
        "/api/tasks/task-up/submissions",
        json={
            "employee_id": "emp-1",
            "artifact_type": "python_code",
            "artifact_reference": "up_v2.py",
            "content": "def square(x):\n    '''Return square.'''\n    return x * x\n",
        },
    ).json()
    client.post(f"/api/submissions/{up_v2['id']}/validate")
    apr = client.post(
        f"/api/submissions/{up_v2['id']}/approve",
        json={"reviewer_id": "manager-1", "reason": "Docstring added"},
    )
    assert apr.status_code == 200

    # Downstream task should now be ASSIGNED and eligible
    down_after = client.get("/api/tasks/task-down").json()
    assert down_after["status"] == "ASSIGNED"

    next_tasks = client.get("/api/workflow/next-tasks").json()
    assert any(t["task_id"] == "task-down" for t in next_tasks)

    wf_status = client.get("/api/workflow/status").json()
    assert wf_status["total_employees"] == 5
    assert len(wf_status["recent_events"]) > 0


def test_database_transaction_failure_rolls_back_atomically(
    client: TestClient, db_session: Session, five_employees: list[dict], monkeypatch
) -> None:
    _setup_task(client, "task-tx", "emp-1")

    def _boom_commit():
        raise SQLAlchemyError("Simulated disk/transaction failure")

    monkeypatch.setattr(db_session, "commit", _boom_commit)
    try:
        try:
            validation_service.create_submission(
                db_session,
                task_id="task-tx",
                employee_id="emp-1",
                artifact_type="python_code",
                artifact_reference="tx.py",
                content="def square(x):\n    return x * x\n",
            )
            assert False, "Expected SQLAlchemyError"
        except SQLAlchemyError:
            db_session.rollback()
    finally:
        monkeypatch.undo()

    # Neither submission nor SUBMITTED task status leaked into the DB
    task_after = client.get("/api/tasks/task-tx").json()
    assert task_after["status"] == "ASSIGNED"
    assert task_after["submission_count"] == 0


def test_api_error_responses_and_health(client: TestClient) -> None:
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    assert client.get("/api/tasks/missing-task").status_code == 404
    assert client.get("/api/submissions/missing-sub").status_code == 404
    assert client.get("/api/submissions/missing-sub/results").status_code == 404
