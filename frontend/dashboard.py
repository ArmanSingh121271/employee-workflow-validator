"""Streamlit Management Dashboard communicating exclusively with the FastAPI backend."""

from __future__ import annotations

import json
import os
from typing import Any

import httpx
import streamlit as st

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")


def api_get(path: str) -> Any:
    with httpx.Client(base_url=API_BASE_URL, timeout=10.0) as client:
        resp = client.get(path)
        resp.raise_for_status()
        return resp.json()


def api_post(path: str, payload: dict[str, Any] | None = None) -> httpx.Response:
    with httpx.Client(base_url=API_BASE_URL, timeout=15.0) as client:
        return client.post(path, json=payload or {})


def api_patch(path: str, payload: dict[str, Any]) -> httpx.Response:
    with httpx.Client(base_url=API_BASE_URL, timeout=10.0) as client:
        return client.patch(path, json=payload)


st.set_page_config(page_title="Employee Workflow Validator", layout="wide")
st.title("Employee Workflow Validator — Management Dashboard")
st.caption(f"Connected to backend API: `{API_BASE_URL}`")

reviewer_id = st.sidebar.text_input("Reviewer ID (Manager)", value="manager-1")
if st.sidebar.button("Refresh Data"):
    st.rerun()

try:
    health = api_get("/health")
    st.sidebar.success(f"API Healthy ({health.get('isolation_mode', 'unknown')})")
    workflow_status = api_get("/api/workflow/status")
    employees = api_get("/api/employees")
    tasks = api_get("/api/tasks")
except httpx.HTTPError as exc:
    st.error(f"Unable to reach backend API at {API_BASE_URL}: {exc}")
    st.stop()

# Summary Metrics
col1, col2, col3, col4 = st.columns(4)
col1.metric("Employees", workflow_status["total_employees"])
col2.metric("Total Tasks", workflow_status["total_tasks"])
col3.metric("Pending Approvals", len(workflow_status["pending_approvals"]))
col4.metric("Blocked Tasks", len(workflow_status["blocked_tasks"]))

tab_overview, tab_approvals, tab_tasks, tab_submit = st.tabs(
    ["Employees & Workflow", "Pending Approvals & Results", "Manage Tasks", "Submit & Validate"]
)

with tab_overview:
    st.subheader("Five Employee Agents Status")
    emp_rows = []
    for emp in employees:
        assigned = emp.get("assigned_tasks", [])
        task_titles = ", ".join(t["title"] for t in assigned) or "Unassigned"
        task_statuses = ", ".join(t["status"] for t in assigned) or "-"
        subs = emp.get("submission_history", [])
        latest = subs[0] if subs else None
        emp_rows.append(
            {
                "Employee ID": emp["id"],
                "Name": emp["display_name"],
                "Role / Dept": emp["role_or_department"],
                "Assigned Task(s)": task_titles,
                "Task Status": task_statuses,
                "Validation": emp.get("latest_validation_status") or "-",
                "Mandatory Passed": latest["mandatory_passed"] if latest else 0,
                "Mandatory Failed": latest["mandatory_failed"] if latest else 0,
                "Approval": emp.get("latest_approval_status") or "-",
                "Dependencies": ", ".join(emp.get("dependencies", [])) or "None",
            }
        )
    st.dataframe(emp_rows, use_container_width=True)

    c_left, c_right = st.columns(2)
    with c_left:
        st.subheader("Blocked Tasks")
        if workflow_status["blocked_tasks"]:
            st.dataframe(workflow_status["blocked_tasks"], use_container_width=True)
        else:
            st.info("No tasks are currently blocked.")

    with c_right:
        st.subheader("Next Eligible Tasks")
        if workflow_status["next_eligible_tasks"]:
            st.dataframe(workflow_status["next_eligible_tasks"], use_container_width=True)
        else:
            st.info("No eligible pending tasks.")

    st.subheader("Recent Workflow Events (Audit Log)")
    if workflow_status["recent_events"]:
        st.dataframe(workflow_status["recent_events"], use_container_width=True)

with tab_approvals:
    st.subheader("Pending Approvals")
    pending = workflow_status["pending_approvals"]
    if not pending:
        st.info("No satisfactory submissions waiting for approval.")
    for item in pending:
        sub_id = item["submission_id"]
        with st.expander(
            f"Submission {sub_id} | Task {item['task_id']} | Employee {item['employee_id']} (v{item['version']})",
            expanded=True,
        ):
            st.write(
                f"Mandatory Passed: **{item['mandatory_passed']}** | Mandatory Failed: **{item['mandatory_failed']}**"
            )
            results = api_get(f"/api/submissions/{sub_id}/results")
            st.dataframe(results, use_container_width=True)

            reason_input = st.text_input(
                "Decision Reason",
                value="All mandatory tests verified.",
                key=f"reason_{sub_id}",
            )
            b1, b2 = st.columns(2)
            if b1.button("Approve Submission", key=f"approve_{sub_id}", type="primary"):
                resp = api_post(
                    f"/api/submissions/{sub_id}/approve",
                    {"reviewer_id": reviewer_id, "reason": reason_input},
                )
                if resp.is_success:
                    st.success(f"Approved {sub_id}")
                    st.rerun()
                else:
                    st.error(resp.json().get("detail", resp.text))
            if b2.button("Reject Submission", key=f"reject_{sub_id}"):
                resp = api_post(
                    f"/api/submissions/{sub_id}/reject",
                    {"reviewer_id": reviewer_id, "reason": reason_input},
                )
                if resp.is_success:
                    st.warning(f"Rejected {sub_id}")
                    st.rerun()
                else:
                    st.error(resp.json().get("detail", resp.text))

    st.divider()
    st.subheader("Inspect Task Submission History & Test Results")
    task_ids = [t["id"] for t in tasks]
    if task_ids:
        selected_task_id = st.selectbox("Select Task", task_ids, key="history_task_select")
        task_subs = api_get(f"/api/tasks/{selected_task_id}/submissions")
        if not task_subs:
            st.info("No submissions recorded for this task yet.")
        for sub in task_subs:
            with st.expander(
                f"v{sub['version']} ({sub['id']}) — Validation: {sub['validation_status']} | Approval: {sub['approval_status']}"
            ):
                if sub["failure_details"]:
                    st.error(sub["failure_details"])
                if sub["test_results"]:
                    st.dataframe(sub["test_results"], use_container_width=True)

with tab_tasks:
    st.subheader("Create New Task with Acceptance Test Case")
    emp_options = [e["id"] for e in employees]
    task_options = [t["id"] for t in tasks]

    with st.form("create_task_form"):
        new_title = st.text_input("Task Title")
        new_desc = st.text_area("Description")
        new_emp = st.selectbox("Assign Employee", [""] + emp_options)
        new_priority = st.selectbox("Priority", ["LOW", "MEDIUM", "HIGH", "CRITICAL"], index=1)
        new_deps = st.multiselect("Dependencies", task_options)
        new_criteria = st.text_input("Acceptance Criteria", value="All mandatory tests must pass.")

        st.markdown("**Mandatory Test Case Definition**")
        tc_name = st.text_input("Test Name", value="Primary Function Test")
        tc_type = st.selectbox(
            "Test Type",
            [
                "python_function",
                "expected_output",
                "data_structure",
                "business_rules",
                "required_files",
                "api_response",
                "error_handling",
            ],
        )
        tc_input = st.text_area("Input Data (JSON)", value='{"function": "solve", "args": [2, 3]}')
        tc_expected = st.text_area("Expected Result (JSON)", value="5")

        if st.form_submit_button("Create Task"):
            try:
                parsed_input = json.loads(tc_input) if tc_input.strip() else {}
                parsed_expected = json.loads(tc_expected)
                payload = {
                    "title": new_title,
                    "description": new_desc,
                    "assigned_employee_id": new_emp or None,
                    "priority": new_priority,
                    "acceptance_criteria": new_criteria,
                    "dependencies": new_deps,
                    "test_cases": [
                        {
                            "name": tc_name,
                            "test_type": tc_type,
                            "input_data": parsed_input,
                            "expected_result": parsed_expected,
                            "is_mandatory": True,
                        }
                    ],
                }
                resp = api_post("/api/tasks", payload)
                if resp.is_success:
                    st.success(f"Created task {resp.json()['id']}")
                    st.rerun()
                else:
                    st.error(resp.json().get("detail", resp.text))
            except json.JSONDecodeError as exc:
                st.error(f"Invalid JSON in test case definition: {exc}")

    st.subheader("Assign / Reassign Existing Task")
    if tasks and employees:
        with st.form("assign_task_form"):
            target_task = st.selectbox("Task", [t["id"] for t in tasks], key="assign_task_id")
            target_emp = st.selectbox("Employee", emp_options, key="assign_emp_id")
            if st.form_submit_button("Assign Employee"):
                resp = api_patch(
                    f"/api/tasks/{target_task}",
                    {"assigned_employee_id": target_emp},
                )
                if resp.is_success:
                    st.success(f"Assigned {target_task} to {target_emp}")
                    st.rerun()
                else:
                    st.error(resp.json().get("detail", resp.text))

with tab_submit:
    st.subheader("Submit Deliverable & Trigger Server-Side Validation")
    if tasks and employees:
        sub_task = st.selectbox("Target Task", [t["id"] for t in tasks], key="sub_task_id")
        sub_emp = st.selectbox("Submitting Employee", [e["id"] for e in employees], key="sub_emp_id")
        sub_type = st.selectbox("Artifact Type", ["python_code", "json_payload", "file_bundle"])
        sub_ref = st.text_input("Artifact Reference", value="deliverable.py")
        sub_content = st.text_area(
            "Deliverable Content",
            height=180,
            value="def compute_net_pay(gross, tax_rate):\n    if gross < 0:\n        raise ValueError('invalid')\n    return round(gross * (1 - tax_rate), 2)\n",
        )
        if st.button("Submit & Validate"):
            create_resp = api_post(
                f"/api/tasks/{sub_task}/submissions",
                {
                    "employee_id": sub_emp,
                    "artifact_type": sub_type,
                    "artifact_reference": sub_ref,
                    "content": sub_content,
                },
            )
            if not create_resp.is_success:
                st.error(create_resp.json().get("detail", create_resp.text))
            else:
                sub_id = create_resp.json()["id"]
                val_resp = api_post(f"/api/submissions/{sub_id}/validate")
                if val_resp.is_success:
                    data = val_resp.json()
                    st.write(f"Validation Status: **{data['validation_status']}**")
                    if data["test_results"]:
                        st.dataframe(data["test_results"], use_container_width=True)
                else:
                    st.error(val_resp.json().get("detail", val_resp.text))
