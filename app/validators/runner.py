"""Standalone isolated test runner executed in a separate subprocess or container.

This module intentionally uses only Python standard library modules so it can run
inside `python -I` (isolated mode) or a minimal `python:3.12-slim` container
without importing the main application or accessing host environment secrets.
"""

from __future__ import annotations

import ast
import contextlib
import io
import json
import sys
import time
import traceback
from typing import Any

BLOCKED_MODULES = frozenset(
    {
        "subprocess",
        "socket",
        "http",
        "urllib",
        "ftplib",
        "smtplib",
        "poplib",
        "imaplib",
        "telnetlib",
        "ssl",
        "shutil",
        "ctypes",
        "multiprocessing",
        "importlib",
        "pty",
        "fcntl",
        "signal",
        "webbrowser",
    }
)

BLOCKED_CALLS = frozenset({"eval", "exec", "compile", "__import__", "open", "input", "breakpoint"})

TYPE_MAP: dict[str, type | tuple[type, ...]] = {
    "str": str,
    "string": str,
    "int": int,
    "integer": int,
    "float": (int, float),
    "number": (int, float),
    "bool": bool,
    "boolean": bool,
    "list": list,
    "array": list,
    "dict": dict,
    "object": dict,
}


def _apply_posix_resource_limits(max_memory_mb: int, cpu_seconds: int) -> None:
    """Apply memory and CPU rlimits on POSIX platforms when available."""
    try:
        import resource  # type: ignore[import-not-found]
    except ImportError:
        return

    mem_bytes = max(64, max_memory_mb) * 1024 * 1024
    try:
        resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, mem_bytes))
    except (ValueError, OSError):
        pass
    try:
        cpu = max(1, cpu_seconds)
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
    except (ValueError, OSError):
        pass


def _audit_ast(source: str) -> None:
    """Reject blatantly dangerous imports/calls before executing untrusted Python code."""
    tree = ast.parse(source, filename="submission.py", mode="exec")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                if root_mod in BLOCKED_MODULES or root_mod == "os":
                    raise PermissionError(f"Blocked module import: {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            mod = (node.module or "").split(".")[0]
            if mod in BLOCKED_MODULES or mod == "os":
                raise PermissionError(f"Blocked module import: {node.module}")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in BLOCKED_CALLS:
                raise PermissionError(f"Blocked builtin call: {node.func.id}")


def _restricted_import(name: str, globals_dict: Any = None, locals_dict: Any = None, fromlist: Any = (), level: int = 0) -> Any:
    root_mod = name.split(".")[0]
    if root_mod in BLOCKED_MODULES or root_mod == "os":
        raise ImportError(f"Import of '{name}' is disabled in the isolated runner")
    return __import__(name, globals_dict, locals_dict, fromlist, level)


def _build_safe_builtins() -> dict[str, Any]:
    raw_builtins = __builtins__ if isinstance(__builtins__, dict) else vars(__builtins__)
    allowed = {
        k: v
        for k, v in raw_builtins.items()
        if k not in BLOCKED_CALLS and k not in {"exit", "quit", "help", "copyright", "credits", "license"}
    }
    allowed["__import__"] = _restricted_import
    return allowed


def _load_submission_namespace(
    content: str, stdin_text: str = ""
) -> tuple[dict[str, Any], str, str]:
    """Execute untrusted Python source inside a restricted namespace and capture stdio."""
    _audit_ast(content)
    namespace: dict[str, Any] = {"__builtins__": _build_safe_builtins(), "__name__": "__submission__"}
    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()
    old_stdin = sys.stdin
    try:
        sys.stdin = io.StringIO(stdin_text)
        with contextlib.redirect_stdout(stdout_buf), contextlib.redirect_stderr(stderr_buf):
            compiled = compile(content, "submission.py", "exec")
            exec(compiled, namespace)  # noqa: S102
    finally:
        sys.stdin = old_stdin
    return namespace, stdout_buf.getvalue()[:4000], stderr_buf.getvalue()[:4000]


def _extract_payload(
    artifact_type: str, content: str, input_data: dict[str, Any]
) -> tuple[Any, str, str]:
    """Extract target data from JSON payload, file bundle, or Python submission."""
    if artifact_type in {"json_payload", "file_bundle"}:
        return json.loads(content), "", ""

    func_name = input_data.get("function")
    stdin_text = str(input_data.get("stdin", ""))
    namespace, stdout_val, stderr_val = _load_submission_namespace(content, stdin_text)
    if func_name:
        if func_name not in namespace or not callable(namespace[func_name]):
            raise KeyError(f"Function '{func_name}' not found in submission")
        args = input_data.get("args", [])
        kwargs = input_data.get("kwargs", {})
        call_out = io.StringIO()
        call_err = io.StringIO()
        with contextlib.redirect_stdout(call_out), contextlib.redirect_stderr(call_err):
            result = namespace[func_name](*args, **kwargs)
        stdout_val = (stdout_val + call_out.getvalue())[:4000]
        stderr_val = (stderr_val + call_err.getvalue())[:4000]
        return result, stdout_val, stderr_val

    target_var = input_data.get("target_var", "result")
    if target_var in namespace:
        return namespace[target_var], stdout_val, stderr_val
    return stdout_val.strip(), stdout_val, stderr_val


def _check_data_structure(value: Any, expected: dict[str, Any]) -> tuple[bool, str]:
    expected_type_name = expected.get("type")
    if expected_type_name:
        py_type = TYPE_MAP.get(str(expected_type_name).lower())
        if py_type is None or not isinstance(value, py_type):
            return False, f"Expected type '{expected_type_name}', got '{type(value).__name__}'"

    if "min_length" in expected:
        if not hasattr(value, "__len__") or len(value) < int(expected["min_length"]):
            return False, f"Expected length >= {expected['min_length']}"

    if isinstance(value, dict):
        for key in expected.get("required_keys", []):
            if key not in value:
                return False, f"Missing required key: '{key}'"
        for field_name, type_name in expected.get("field_types", {}).items():
            if field_name not in value:
                return False, f"Missing field '{field_name}' for type check"
            py_type = TYPE_MAP.get(str(type_name).lower())
            if py_type is not None and not isinstance(value[field_name], py_type):
                return (
                    False,
                    f"Field '{field_name}' expected type '{type_name}', got '{type(value[field_name]).__name__}'",
                )
    return True, ""


def _evaluate_rule(value: Any, rule: dict[str, Any]) -> tuple[bool, str]:
    field = rule.get("field")
    actual = value.get(field) if (field and isinstance(value, dict)) else value
    op = rule.get("op", "==")
    target = rule.get("value")

    if op == "==":
        ok = actual == target
    elif op == "!=":
        ok = actual != target
    elif op == ">=":
        ok = actual is not None and actual >= target
    elif op == "<=":
        ok = actual is not None and actual <= target
    elif op == ">":
        ok = actual is not None and actual > target
    elif op == "<":
        ok = actual is not None and actual < target
    elif op == "in":
        ok = actual in target
    elif op == "contains":
        ok = actual is not None and target in actual
    elif op == "non_empty":
        ok = bool(actual)
    else:
        return False, f"Unsupported business rule operator: {op}"

    if not ok:
        label = field or "value"
        return False, f"Business rule failed: {label} ({actual!r}) {op} {target!r}"
    return True, ""


def _run_single_test(
    test_case: dict[str, Any], artifact_type: str, content: str
) -> dict[str, Any]:
    start = time.perf_counter()
    test_id = test_case["id"]
    test_name = test_case["name"]
    test_type = test_case["test_type"]
    is_mandatory = bool(test_case["is_mandatory"])
    input_data = test_case.get("input_data") or {}
    if not isinstance(input_data, dict):
        input_data = {}
    expected = test_case.get("expected_result")

    stdout_val = ""
    stderr_val = ""
    actual_repr = ""

    try:
        if test_type == "expected_output":
            actual, stdout_val, stderr_val = _extract_payload(artifact_type, content, input_data)
            if isinstance(expected, dict) and "stdout" in expected:
                actual_str = stdout_val.strip()
                exp_str = str(expected["stdout"]).strip()
                passed = actual_str == exp_str
                actual_repr = actual_str
                err = "" if passed else f"Expected stdout {exp_str!r}, got {actual_str!r}"
            elif isinstance(expected, dict) and "value" in expected:
                passed = actual == expected["value"]
                actual_repr = repr(actual)
                err = "" if passed else f"Expected {expected['value']!r}, got {actual!r}"
            else:
                passed = actual == expected
                actual_repr = repr(actual)
                err = "" if passed else f"Expected {expected!r}, got {actual!r}"

        elif test_type == "python_function":
            if artifact_type != "python_code":
                raise ValueError("python_function test requires artifact_type='python_code'")
            actual, stdout_val, stderr_val = _extract_payload(artifact_type, content, input_data)
            actual_repr = repr(actual)
            if isinstance(expected, dict) and "equals" in expected:
                passed = actual == expected["equals"]
                err = "" if passed else f"Expected {expected['equals']!r}, got {actual!r}"
            elif isinstance(expected, dict) and "contains" in expected:
                passed = expected["contains"] in actual
                err = "" if passed else f"Expected {expected['contains']!r} in {actual!r}"
            else:
                passed = actual == expected
                err = "" if passed else f"Expected {expected!r}, got {actual!r}"

        elif test_type == "error_handling":
            if artifact_type != "python_code":
                raise ValueError("error_handling test requires artifact_type='python_code'")
            func_name = input_data.get("function")
            if not func_name:
                raise ValueError("error_handling test requires input_data.function")
            namespace, stdout_val, stderr_val = _load_submission_namespace(
                content, str(input_data.get("stdin", ""))
            )
            if func_name not in namespace or not callable(namespace[func_name]):
                raise KeyError(f"Function '{func_name}' not found in submission")
            args = input_data.get("args", [])
            kwargs = input_data.get("kwargs", {})
            expected_exc = (
                expected.get("exception") if isinstance(expected, dict) else str(expected)
            )
            msg_contains = (
                expected.get("message_contains") if isinstance(expected, dict) else None
            )
            raised_exc: Exception | None = None
            try:
                ret = namespace[func_name](*args, **kwargs)
                actual_repr = repr(ret)
            except Exception as exc:  # noqa: BLE001
                raised_exc = exc
                actual_repr = f"{type(exc).__name__}: {exc}"

            if raised_exc is None:
                passed = False
                err = f"Expected exception '{expected_exc}', but function returned {actual_repr}"
            elif expected_exc and type(raised_exc).__name__ != expected_exc:
                passed = False
                err = f"Expected exception '{expected_exc}', got '{type(raised_exc).__name__}'"
            elif msg_contains and msg_contains not in str(raised_exc):
                passed = False
                err = f"Exception message {str(raised_exc)!r} missing {msg_contains!r}"
            else:
                passed = True
                err = ""

        elif test_type == "data_structure":
            actual, stdout_val, stderr_val = _extract_payload(artifact_type, content, input_data)
            actual_repr = json.dumps(actual, default=str)[:1000]
            if not isinstance(expected, dict):
                raise ValueError("data_structure test requires dict expected_result")
            passed, err = _check_data_structure(actual, expected)

        elif test_type == "business_rules":
            actual, stdout_val, stderr_val = _extract_payload(artifact_type, content, input_data)
            actual_repr = json.dumps(actual, default=str)[:1000]
            rules = expected.get("rules", []) if isinstance(expected, dict) else []
            if not rules:
                raise ValueError("business_rules test requires expected_result.rules")
            passed = True
            err = ""
            for rule in rules:
                ok, reason = _evaluate_rule(actual, rule)
                if not ok:
                    passed = False
                    err = reason
                    break

        elif test_type == "required_files":
            bundle = json.loads(content)
            if not isinstance(bundle, dict):
                raise ValueError("required_files test expects JSON object mapping filenames to contents")
            actual_repr = json.dumps(sorted(bundle.keys()))
            exp_dict = expected if isinstance(expected, dict) else {"files": expected or []}
            required_files = exp_dict.get("files", [])
            non_empty = bool(exp_dict.get("non_empty", True))
            contains_map = exp_dict.get("contains", {})
            passed = True
            err = ""
            for fname in required_files:
                if fname not in bundle:
                    passed = False
                    err = f"Missing required file: {fname}"
                    break
                if non_empty and not str(bundle[fname]).strip():
                    passed = False
                    err = f"Required file is empty: {fname}"
                    break
            if passed:
                for fname, needle in contains_map.items():
                    if fname not in bundle or needle not in str(bundle[fname]):
                        passed = False
                        err = f"File '{fname}' missing expected content: {needle!r}"
                        break

        elif test_type == "api_response":
            actual, stdout_val, stderr_val = _extract_payload(artifact_type, content, input_data)
            actual_repr = json.dumps(actual, default=str)[:1000]
            if not isinstance(actual, dict):
                passed = False
                err = f"Expected API response dict, got {type(actual).__name__}"
            elif not isinstance(expected, dict):
                raise ValueError("api_response test requires dict expected_result")
            else:
                passed = True
                err = ""
                if "status_code" in expected and actual.get("status_code") != expected["status_code"]:
                    passed = False
                    err = f"Expected status_code {expected['status_code']}, got {actual.get('status_code')}"
                body = actual.get("body", {})
                if passed and "required_body_keys" in expected:
                    if not isinstance(body, dict):
                        passed = False
                        err = "Response body is not an object"
                    else:
                        for key in expected["required_body_keys"]:
                            if key not in body:
                                passed = False
                                err = f"Response body missing key: '{key}'"
                                break
                if passed and "body_equals" in expected:
                    if body != expected["body_equals"]:
                        passed = False
                        err = f"Expected body {expected['body_equals']!r}, got {body!r}"
        else:
            raise ValueError(f"Unsupported test_type: {test_type}")

        elapsed = round((time.perf_counter() - start) * 1000.0, 2)
        return {
            "test_case_id": test_id,
            "test_name": test_name,
            "is_mandatory": is_mandatory,
            "status": "PASS" if passed else "FAIL",
            "actual_output": actual_repr[:2000],
            "error_message": err[:1000],
            "stdout": stdout_val,
            "stderr": stderr_val,
            "execution_time_ms": elapsed,
        }
    except Exception as exc:  # noqa: BLE001
        elapsed = round((time.perf_counter() - start) * 1000.0, 2)
        tb = traceback.format_exc(limit=3)
        return {
            "test_case_id": test_id,
            "test_name": test_name,
            "is_mandatory": is_mandatory,
            "status": "ERROR",
            "actual_output": actual_repr[:2000],
            "error_message": f"{type(exc).__name__}: {exc}"[:1000],
            "stdout": stdout_val,
            "stderr": (stderr_val + "\n" + tb).strip()[:4000],
            "execution_time_ms": elapsed,
        }


def main() -> int:
    if len(sys.argv) != 2:
        sys.stderr.write("Usage: runner.py <payload.json>\n")
        return 2

    payload_path = sys.argv[1]
    with open(payload_path, "r", encoding="utf-8") as fh:
        payload = json.load(fh)

    max_mem = int(payload.get("max_memory_mb", 256))
    cpu_limit = int(payload.get("cpu_limit_seconds", 5))
    _apply_posix_resource_limits(max_mem, cpu_limit)

    artifact_type = payload["artifact_type"]
    content = payload["content"]
    test_cases = payload["test_cases"]

    results = [_run_single_test(tc, artifact_type, content) for tc in test_cases]
    sys.stdout.write(json.dumps({"results": results}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
