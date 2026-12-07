"""Isolated Python and artifact validator executing test cases out-of-process."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from app.config import get_settings
from app.validators.base_validator import (
    BaseValidator,
    RunnerUnavailableError,
    SingleTestResult,
    TestCaseSpec,
    ValidationExecutionContext,
)

RUNNER_SCRIPT_PATH = Path(__file__).resolve().parent / "runner.py"


class PythonValidator(BaseValidator):
    """Validates employee deliverables in an isolated subprocess or Docker container."""

    def __init__(self, isolation_mode: str | None = None) -> None:
        self.settings = get_settings()
        self.isolation_mode = (isolation_mode or self.settings.isolation_mode).lower().strip()

    def validate(self, context: ValidationExecutionContext) -> list[SingleTestResult]:
        if self.isolation_mode == "disabled":
            raise RunnerUnavailableError(
                "Isolated test runner is disabled; unsafe in-process execution is prohibited."
            )
        if self.isolation_mode not in {"subprocess", "docker"}:
            raise RunnerUnavailableError(f"Unsupported isolation mode: {self.isolation_mode}")
        if not RUNNER_SCRIPT_PATH.exists():
            raise RunnerUnavailableError("Isolated runner script is missing.")

        if self.isolation_mode == "docker" and not shutil.which("docker"):
            raise RunnerUnavailableError(
                "Docker isolation requested, but the 'docker' binary is unavailable."
            )

        results: list[SingleTestResult] = []
        # Execute each test case individually so a timeout in one test never aborts sibling tests.
        for tc in context.test_cases:
            results.append(self._execute_one_test(context, tc))
        return results

    def _execute_one_test(
        self, context: ValidationExecutionContext, tc: TestCaseSpec
    ) -> SingleTestResult:
        timeout = min(
            max(1, tc.timeout_seconds or self.settings.validation_default_timeout_seconds),
            self.settings.validation_max_timeout_seconds,
        )

        with tempfile.TemporaryDirectory(prefix="ewv_sandbox_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            runner_copy = tmp_path / "runner.py"
            payload_file = tmp_path / "payload.json"

            shutil.copyfile(RUNNER_SCRIPT_PATH, runner_copy)
            payload = {
                "artifact_type": context.artifact_type,
                "content": context.content,
                "max_memory_mb": self.settings.validation_max_memory_mb,
                "cpu_limit_seconds": min(timeout, self.settings.validation_cpu_limit_seconds),
                "test_cases": [
                    {
                        "id": tc.id,
                        "name": tc.name,
                        "test_type": tc.test_type,
                        "is_mandatory": tc.is_mandatory,
                        "input_data": tc.input_data,
                        "expected_result": tc.expected_result,
                    }
                ],
            }
            payload_file.write_text(json.dumps(payload), encoding="utf-8")

            cmd = self._build_command(tmp_path, runner_copy, payload_file)
            clean_env = self._build_scrubbed_env()

            try:
                proc = subprocess.run(
                    cmd,
                    cwd=tmp_dir,
                    env=clean_env,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                return SingleTestResult(
                    test_case_id=tc.id,
                    test_name=tc.name,
                    is_mandatory=tc.is_mandatory,
                    status="TIMEOUT",
                    error_message=f"Execution timed out after {timeout}s",
                    stdout=(exc.stdout or "")[:2000] if isinstance(exc.stdout, str) else "",
                    stderr=(exc.stderr or "")[:2000] if isinstance(exc.stderr, str) else "",
                    execution_time_ms=float(timeout * 1000),
                )
            except OSError as exc:
                raise RunnerUnavailableError(f"Failed to launch isolated runner: {exc}") from exc

            if proc.returncode != 0:
                if self.isolation_mode == "docker":
                    raise RunnerUnavailableError(
                        f"Container runner exited with code {proc.returncode}: {proc.stderr[:400]}"
                    )
                return SingleTestResult(
                    test_case_id=tc.id,
                    test_name=tc.name,
                    is_mandatory=tc.is_mandatory,
                    status="ERROR",
                    error_message=f"Runner exited with code {proc.returncode}",
                    stdout=proc.stdout[:2000],
                    stderr=proc.stderr[:2000],
                    execution_time_ms=0.0,
                )

            try:
                parsed = json.loads(proc.stdout)
                item = parsed["results"][0]
                return SingleTestResult(
                    test_case_id=item["test_case_id"],
                    test_name=item["test_name"],
                    is_mandatory=bool(item["is_mandatory"]),
                    status=item["status"],
                    actual_output=item.get("actual_output", ""),
                    error_message=item.get("error_message", ""),
                    stdout=item.get("stdout", ""),
                    stderr=item.get("stderr", ""),
                    execution_time_ms=float(item.get("execution_time_ms", 0.0)),
                )
            except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
                return SingleTestResult(
                    test_case_id=tc.id,
                    test_name=tc.name,
                    is_mandatory=tc.is_mandatory,
                    status="ERROR",
                    error_message=f"Malformed runner output: {exc}",
                    stdout=proc.stdout[:2000],
                    stderr=proc.stderr[:2000],
                    execution_time_ms=0.0,
                )

    def _build_command(self, tmp_path: Path, runner_copy: Path, payload_file: Path) -> list[str]:
        if self.isolation_mode == "docker":
            return [
                "docker",
                "run",
                "--rm",
                "--network=none",
                "--read-only",
                f"--memory={self.settings.validation_max_memory_mb}m",
                "--cpus=1",
                "--pids-limit=64",
                "--security-opt=no-new-privileges",
                "-v",
                f"{tmp_path}:/sandbox:ro",
                self.settings.validation_runner_image,
                "python",
                "-I",
                "/sandbox/runner.py",
                "/sandbox/payload.json",
            ]
        return [sys.executable, "-I", str(runner_copy), str(payload_file)]

    @staticmethod
    def _build_scrubbed_env() -> dict[str, str]:
        """Return minimal environment without application secrets or database URLs."""
        env: dict[str, str] = {"PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
        if os.name == "nt" and "SYSTEMROOT" in os.environ:
            env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        if "PATH" in os.environ:
            env["PATH"] = os.environ["PATH"]
        return env
