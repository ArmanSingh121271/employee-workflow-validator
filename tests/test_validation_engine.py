"""Tests for server-side isolated validation, test types, timeouts, and security."""

import os

from fastapi.testclient import TestClient

from app.config import get_settings
from app.validators.python_validator import PythonValidator


def _create_python_task(
    client: TestClient,
    task_id: str,
    employee_id: str,
    test_cases: list[dict],
) -> dict:
    resp = client.post(
        "/api/tasks",
        json={
            "id": task_id,
            "title": f"Task {task_id}",
            "assigned_employee_id": employee_id,
            "test_cases": test_cases,
        },
    )
    assert resp.status_code == 201
    return resp.json()


def test_valid_submission_all_mandatory_pass_even_with_optional_failure(
    client: TestClient, five_employees: list[dict]
) -> None:
    _create_python_task(
        client,
        "task-pass",
        "emp-1",
        [
            {
                "name": "Add positive",
                "test_type": "python_function",
                "input_data": {"function": "add", "args": [2, 3]},
                "expected_result": 5,
                "is_mandatory": True,
            },
            {
                "name": "Optional string support",
                "test_type": "python_function",
                "input_data": {"function": "add", "args": ["a", "b"]},
                "expected_result": "ab",
                "is_mandatory": False,
            },
        ],
    )

    sub_resp = client.post(
        "/api/tasks/task-pass/submissions",
        json={
            "employee_id": "emp-1",
            "artifact_type": "python_code",
            "artifact_reference": "add_v1.py",
            "content": "def add(a, b):\n    return int(a) + int(b)\n",
        },
    )
    assert sub_resp.status_code == 201
    sub = sub_resp.json()
    assert sub["validation_status"] == "PENDING"
    assert sub["version"] == 1

    val_resp = client.post(f"/api/submissions/{sub['id']}/validate")
    assert val_resp.status_code == 200
    report = val_resp.json()
    assert report["validation_status"] == "SATISFACTORY"
    assert report["mandatory_passed"] == 1
    assert report["mandatory_failed"] == 0
    assert report["optional_failed"] == 1

    res_resp = client.get(f"/api/submissions/{sub['id']}/results")
    assert res_resp.status_code == 200
    assert len(res_resp.json()) == 2


def test_invalid_submission_rejected_at_api_boundary(
    client: TestClient, five_employees: list[dict]
) -> None:
    _create_python_task(
        client,
        "task-inv",
        "emp-1",
        [
            {
                "name": "Simple",
                "test_type": "expected_output",
                "expected_result": {"stdout": "ok"},
                "is_mandatory": True,
            }
        ],
    )

    empty_resp = client.post(
        "/api/tasks/task-inv/submissions",
        json={
            "employee_id": "emp-1",
            "artifact_type": "python_code",
            "artifact_reference": "empty.py",
            "content": "   \n  ",
        },
    )
    assert empty_resp.status_code == 422

    bad_type = client.post(
        "/api/tasks/task-inv/submissions",
        json={
            "employee_id": "emp-1",
            "artifact_type": "executable_binary",
            "artifact_reference": "bad.exe",
            "content": "binary",
        },
    )
    assert bad_type.status_code == 422


def test_unauthorized_submission_blocked(
    client: TestClient, five_employees: list[dict]
) -> None:
    _create_python_task(
        client,
        "task-auth",
        "emp-1",
        [
            {
                "name": "Output check",
                "test_type": "expected_output",
                "expected_result": {"stdout": "hello"},
                "is_mandatory": True,
            }
        ],
    )
    resp = client.post(
        "/api/tasks/task-auth/submissions",
        json={
            "employee_id": "emp-2",
            "artifact_type": "python_code",
            "artifact_reference": "spoof.py",
            "content": "print('hello')",
        },
    )
    assert resp.status_code == 403


def test_one_and_multiple_mandatory_tests_failing(
    client: TestClient, five_employees: list[dict]
) -> None:
    _create_python_task(
        client,
        "task-multi-fail",
        "emp-2",
        [
            {
                "name": "Case 1",
                "test_type": "python_function",
                "input_data": {"function": "double", "args": [3]},
                "expected_result": 6,
                "is_mandatory": True,
            },
            {
                "name": "Case 2",
                "test_type": "python_function",
                "input_data": {"function": "double", "args": [5]},
                "expected_result": 10,
                "is_mandatory": True,
            },
        ],
    )

    # One failing (returns 6 for 3, wrong for 5)
    sub1 = client.post(
        "/api/tasks/task-multi-fail/submissions",
        json={
            "employee_id": "emp-2",
            "artifact_type": "python_code",
            "artifact_reference": "v1.py",
            "content": "def double(x):\n    return 6\n",
        },
    ).json()
    val1 = client.post(f"/api/submissions/{sub1['id']}/validate").json()
    assert val1["validation_status"] == "UNSATISFACTORY"
    assert val1["mandatory_passed"] == 1
    assert val1["mandatory_failed"] == 1

    # Both failing
    sub2 = client.post(
        "/api/tasks/task-multi-fail/submissions",
        json={
            "employee_id": "emp-2",
            "artifact_type": "python_code",
            "artifact_reference": "v2.py",
            "content": "def double(x):\n    return 0\n",
        },
    ).json()
    val2 = client.post(f"/api/submissions/{sub2['id']}/validate").json()
    assert val2["validation_status"] == "UNSATISFACTORY"
    assert val2["mandatory_passed"] == 0
    assert val2["mandatory_failed"] == 2
    assert "Case 1" in val2["failure_details"]
    assert "Case 2" in val2["failure_details"]


def test_execution_timeout_marks_unsatisfactory(
    client: TestClient, five_employees: list[dict]
) -> None:
    _create_python_task(
        client,
        "task-timeout",
        "emp-3",
        [
            {
                "name": "Infinite loop guard",
                "test_type": "python_function",
                "input_data": {"function": "spin", "args": []},
                "expected_result": 1,
                "is_mandatory": True,
                "timeout_seconds": 1,
            }
        ],
    )
    sub = client.post(
        "/api/tasks/task-timeout/submissions",
        json={
            "employee_id": "emp-3",
            "artifact_type": "python_code",
            "artifact_reference": "loop.py",
            "content": "def spin():\n    while True:\n        pass\n",
        },
    ).json()

    val = client.post(f"/api/submissions/{sub['id']}/validate")
    assert val.status_code == 200
    body = val.json()
    assert body["validation_status"] == "UNSATISFACTORY"
    assert body["mandatory_failed"] == 1
    assert body["test_results"][0]["status"] == "TIMEOUT"


def test_missing_mandatory_test_configuration(
    client: TestClient, five_employees: list[dict]
) -> None:
    _create_python_task(
        client,
        "task-noconfig",
        "emp-4",
        [
            {
                "name": "Only optional test",
                "test_type": "expected_output",
                "expected_result": {"stdout": "ok"},
                "is_mandatory": False,
            }
        ],
    )
    sub = client.post(
        "/api/tasks/task-noconfig/submissions",
        json={
            "employee_id": "emp-4",
            "artifact_type": "python_code",
            "artifact_reference": "ok.py",
            "content": "print('ok')",
        },
    ).json()

    val = client.post(f"/api/submissions/{sub['id']}/validate")
    assert val.status_code == 200
    assert val.json()["validation_status"] == "INVALID_CONFIGURATION"


def test_all_seven_test_types_and_security_isolation(
    client: TestClient, five_employees: list[dict], monkeypatch
) -> None:
    # Security check: untrusted code cannot import os/subprocess or leak host env secrets.
    monkeypatch.setenv("TOP_SECRET_API_KEY", "do-not-leak-12345")
    _create_python_task(
        client,
        "task-sec",
        "emp-1",
        [
            {
                "name": "Blocked import check",
                "test_type": "python_function",
                "input_data": {"function": "steal", "args": []},
                "expected_result": "nope",
                "is_mandatory": True,
            }
        ],
    )
    sec_sub = client.post(
        "/api/tasks/task-sec/submissions",
        json={
            "employee_id": "emp-1",
            "artifact_type": "python_code",
            "artifact_reference": "steal.py",
            "content": "import os\ndef steal():\n    return os.getenv('TOP_SECRET_API_KEY')\n",
        },
    ).json()
    sec_val = client.post(f"/api/submissions/{sec_sub['id']}/validate").json()
    assert sec_val["validation_status"] == "UNSATISFACTORY"
    assert "do-not-leak-12345" not in str(sec_val)
    assert sec_val["test_results"][0]["status"] == "ERROR"

    # Fail-closed when isolation_mode is disabled
    monkeypatch.setenv("ISOLATION_MODE", "disabled")
    get_settings.cache_clear()
    try:
        disabled_val = client.post(f"/api/submissions/{sec_sub['id']}/validate")
        assert disabled_val.status_code == 503
    finally:
        monkeypatch.delenv("ISOLATION_MODE", raising=False)
        get_settings.cache_clear()

    # Verify scrubbed env helper itself contains no secret env keys
    scrubbed = PythonValidator._build_scrubbed_env()
    assert "TOP_SECRET_API_KEY" not in scrubbed
    assert "DATABASE_URL" not in scrubbed

    # Verify data_structure, business_rules, required_files, api_response, error_handling, expected_output
    _create_python_task(
        client,
        "task-bundle",
        "emp-5",
        [
            {
                "name": "Files exist",
                "test_type": "required_files",
                "expected_result": {
                    "files": ["README.md", "manifest.json"],
                    "contains": {"README.md": "Release"},
                },
                "is_mandatory": True,
            }
        ],
    )
    bundle_sub = client.post(
        "/api/tasks/task-bundle/submissions",
        json={
            "employee_id": "emp-5",
            "artifact_type": "file_bundle",
            "artifact_reference": "release_bundle.json",
            "content": '{"README.md": "# Release 1.0", "manifest.json": "{\\"ok\\": true}"}',
        },
    ).json()
    bundle_val = client.post(f"/api/submissions/{bundle_sub['id']}/validate").json()
    assert bundle_val["validation_status"] == "SATISFACTORY"
    assert os.getenv("TOP_SECRET_API_KEY") == "do-not-leak-12345"


def test_remaining_test_types_expected_output_schema_rules_api_and_errors(
    client: TestClient, five_employees: list[dict]
) -> None:
    _create_python_task(
        client,
        "task-types",
        "emp-3",
        [
            {
                "name": "Stdout match",
                "test_type": "expected_output",
                "expected_result": {"stdout": "ready"},
                "is_mandatory": True,
            },
            {
                "name": "API response check",
                "test_type": "api_response",
                "input_data": {"function": "handle_request", "args": ["GET", "/health", {}]},
                "expected_result": {"status_code": 200, "required_body_keys": ["ok"]},
                "is_mandatory": True,
            },
            {
                "name": "Error handling check",
                "test_type": "error_handling",
                "input_data": {"function": "divide", "args": [10, 0]},
                "expected_result": {"exception": "ZeroDivisionError"},
                "is_mandatory": True,
            },
        ],
    )
    py_sub = client.post(
        "/api/tasks/task-types/submissions",
        json={
            "employee_id": "emp-3",
            "artifact_type": "python_code",
            "artifact_reference": "service.py",
            "content": (
                "print('ready')\n"
                "def handle_request(method, path, payload):\n"
                "    return {'status_code': 200, 'body': {'ok': True}}\n"
                "def divide(a, b):\n"
                "    if b == 0:\n"
                "        raise ZeroDivisionError('zero')\n"
                "    return a / b\n"
            ),
        },
    ).json()
    py_val = client.post(f"/api/submissions/{py_sub['id']}/validate").json()
    assert py_val["validation_status"] == "SATISFACTORY"
    assert py_val["mandatory_passed"] == 3

    _create_python_task(
        client,
        "task-json-rules",
        "emp-4",
        [
            {
                "name": "Schema check",
                "test_type": "data_structure",
                "expected_result": {
                    "type": "dict",
                    "required_keys": ["currency", "net_pay"],
                    "field_types": {"currency": "str", "net_pay": "float"},
                },
                "is_mandatory": True,
            },
            {
                "name": "Business rules check",
                "test_type": "business_rules",
                "expected_result": {
                    "rules": [
                        {"field": "net_pay", "op": ">=", "value": 0},
                        {"field": "currency", "op": "==", "value": "USD"},
                    ]
                },
                "is_mandatory": True,
            },
        ],
    )
    json_sub = client.post(
        "/api/tasks/task-json-rules/submissions",
        json={
            "employee_id": "emp-4",
            "artifact_type": "json_payload",
            "artifact_reference": "ledger.json",
            "content": '{"currency": "USD", "net_pay": 850.5}',
        },
    ).json()
    json_val = client.post(f"/api/submissions/{json_sub['id']}/validate").json()
    assert json_val["validation_status"] == "SATISFACTORY"
    assert json_val["mandatory_passed"] == 2

