"""Tests for employee management, task creation, assignment, and demo seeding."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from scripts.seed_demo_data import seed_demo_data


def test_employee_creation_and_retrieval(client: TestClient) -> None:
    create_resp = client.post(
        "/api/employees",
        json={
            "id": "emp-1",
            "display_name": "Employee 1 - Alice",
            "role_or_department": "Backend Engineering",
        },
    )
    assert create_resp.status_code == 201
    data = create_resp.json()
    assert data["id"] == "emp-1"
    assert data["display_name"] == "Employee 1 - Alice"
    assert data["role_or_department"] == "Backend Engineering"

    dup_resp = client.post(
        "/api/employees",
        json={
            "id": "emp-1",
            "display_name": "Duplicate",
            "role_or_department": "QA",
        },
    )
    assert dup_resp.status_code == 409

    list_resp = client.get("/api/employees")
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1

    get_resp = client.get("/api/employees/emp-1")
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == "emp-1"

    missing_resp = client.get("/api/employees/emp-999")
    assert missing_resp.status_code == 404


def test_task_creation_and_assignment(client: TestClient, five_employees: list[dict]) -> None:
    assert len(five_employees) == 5

    create_resp = client.post(
        "/api/tasks",
        json={
            "id": "task-alpha",
            "title": "Build Adder",
            "description": "Write add(a, b)",
            "priority": "HIGH",
            "acceptance_criteria": "add(2, 3) == 5",
            "test_cases": [
                {
                    "name": "Add positive integers",
                    "test_type": "python_function",
                    "input_data": {"function": "add", "args": [2, 3]},
                    "expected_result": 5,
                    "is_mandatory": True,
                }
            ],
        },
    )
    assert create_resp.status_code == 201
    task = create_resp.json()
    assert task["status"] == "CREATED"
    assert task["assigned_employee_id"] is None
    assert len(task["test_cases"]) == 1

    patch_resp = client.patch(
        "/api/tasks/task-alpha",
        json={"assigned_employee_id": "emp-1"},
    )
    assert patch_resp.status_code == 200
    updated = patch_resp.json()
    assert updated["assigned_employee_id"] == "emp-1"
    assert updated["status"] == "ASSIGNED"

    emp_resp = client.get("/api/employees/emp-1")
    assert emp_resp.status_code == 200
    emp_data = emp_resp.json()
    assert len(emp_data["assigned_tasks"]) == 1
    assert emp_data["assigned_tasks"][0]["id"] == "task-alpha"


def test_seed_demo_data_creates_five_employees_and_tasks(
    db_session: Session, client: TestClient
) -> None:
    summary = seed_demo_data(db_session)
    assert summary["employees_created"] == 5
    assert summary["tasks_created"] == 5

    # Idempotent second run
    second = seed_demo_data(db_session)
    assert second["employees_created"] == 0
    assert second["tasks_created"] == 0

    emp_list = client.get("/api/employees").json()
    assert len(emp_list) == 5

    tasks = client.get("/api/tasks").json()
    assert len(tasks) == 5
    status_by_id = {t["id"]: t["status"] for t in tasks}
    assert status_by_id["task-1"] == "SATISFACTORY"
    assert status_by_id["task-4"] == "BLOCKED"
    assert status_by_id["task-5"] == "BLOCKED"
