from __future__ import annotations

import json
import os
import subprocess
import threading
import re
from collections.abc import Mapping
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4
from hashlib import sha256
from capability_agent.runtime.execution_queue import ExecutionQueue


_SOURCE_EXECUTION_QUEUE = ExecutionQueue(capacity=int(os.environ.get('CAPSTONE_DOMAIN_EXECUTION_CAPACITY', '8')))


def source_execution_queue():
    """One source owner budget for every adapter entry in this process."""
    return _SOURCE_EXECUTION_QUEUE


def execution_receipt_writer(root, task_id):
    directory = Path(root) / task_id / 'execution-receipts'
    path = directory / (uuid4().hex + '.json')
    def persist(receipt):
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = directory / ('.' + uuid4().hex + '.tmp')
        try:
            with temporary.open('x', encoding='utf-8') as stream:
                temporary.chmod(0o600)
                json.dump(receipt, stream, ensure_ascii=False, separators=(',', ':'))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
            if os.name == 'posix':
                descriptor = os.open(directory, os.O_RDONLY)
                try:
                    os.fsync(descriptor)
                finally:
                    os.close(descriptor)
        finally:
            temporary.unlink(missing_ok=True)
    return persist


# Keep this allowlist deliberately small.  These names are runtime inputs for
# executable lookup, locale/time handling, temporary files, Python stream
# encoding/buffering, or Windows process startup; provider, domain, and
# business variables are never ambient inputs to the simulator.
_RUNTIME_ENVIRONMENT_NAMES = frozenset(
    {
        "COMSPEC",
        # Trusted operator installation identity. These exact names cannot be
        # supplied by semantic tool input. No prefix family is admitted.
        "CAPSTONE_GRID_MODEL_LIBRARY_DIR",
        "CAPSTONE_POWERMCP_MANAGED_ROOT",
        "CAPSTONE_POWERMCP_INSTALL_ID",
        "CAPSTONE_POWERMCP_DESCRIPTOR_SHA256",
        "__CF_USER_TEXT_ENCODING",
        "LANG",
        "LANGUAGE",
        "PATH",
        "PATHEXT",
        "PYTHONHASHSEED",
        "PYTHONIOENCODING",
        "PYTHONUNBUFFERED",
        "PYTHONUTF8",
        "SYSTEMROOT",
        "TEMP",
        "TMP",
        "TMPDIR",
        "TZ",
        "WINDIR",
    }
)
# These are the POSIX locale categories consumed by the C/Python runtime.  Do
# not use an ``LC_`` prefix wildcard: an unknown variable must not become an
# ambient channel just because it resembles a locale setting.
_LOCALE_ENVIRONMENT_NAMES = frozenset(
    {
        "LC_ALL",
        "LC_COLLATE",
        "LC_CTYPE",
        "LC_MESSAGES",
        "LC_MONETARY",
        "LC_NUMERIC",
        "LC_TIME",
    }
)


def _is_runtime_environment_name(name: str) -> bool:
    """Return whether an environment name is needed by the simulator runtime."""

    normalized = name.upper()
    return normalized in _RUNTIME_ENVIRONMENT_NAMES or normalized in _LOCALE_ENVIRONMENT_NAMES


def sanitize_environment(
    environment: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Allow only portable runtime inputs before starting the simulator process."""

    source = dict(os.environ if environment is None else environment)
    return {
        name: value
        for name, value in source.items()
        if _is_runtime_environment_name(name)
    }


def prepare_runtime_environment(environment: Mapping[str, str]) -> dict[str, str]:
    """Freeze the trusted installation for every transport of this endpoint."""
    selected = sanitize_environment(environment)
    managed = selected.get("CAPSTONE_POWERMCP_MANAGED_ROOT")
    if managed and "CAPSTONE_POWERMCP_INSTALL_ID" not in selected:
        try:
            pointer = json.loads((Path(managed) / "current.json").read_text())
            if not (re.fullmatch(r"installs/[a-f0-9]{32}", pointer["install_id"])
                and re.fullmatch(r"[a-f0-9]{64}", pointer["descriptor_sha256"])):
                raise ValueError("invalid managed runtime pointer")
            selected["CAPSTONE_POWERMCP_INSTALL_ID"] = pointer["install_id"]
            selected["CAPSTONE_POWERMCP_DESCRIPTOR_SHA256"] = pointer["descriptor_sha256"]
        except (OSError, ValueError, KeyError, TypeError):
            selected["CAPSTONE_POWERMCP_INSTALL_ID"] = "unavailable"
    return selected


class GridctlClientError(RuntimeError):
    """The simulator transport could not produce a valid response."""


class SimulatorOperationError(GridctlClientError):
    """The simulator reported an untyped operation failure."""


class SimulatorCapabilityError(GridctlClientError):
    """The simulator returned a typed capability error envelope."""

    def __init__(self, error: dict[str, object]) -> None:
        super().__init__(str(error.get("message", "Grid capability failed")))
        self.error = error


DEFAULT_MAX_OUTPUT_BYTES = 2 * 1024 * 1024
DEFAULT_MAX_OPERATOR_OUTPUT_BYTES = 4 * 1024 * 1024 + 64 * 1024


class GridctlExecutor:
    """Invoke the fixed gridctl capability protocol."""

    def __init__(
        self,
        *,
        executable: Path,
        workspace: Path,
        timeout_seconds: float = 60,
        max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
        max_operator_output_bytes: int = DEFAULT_MAX_OPERATOR_OUTPUT_BYTES,
        environ: Mapping[str, str] | None = None,
        environment: Mapping[str, str] | None = None,
    ) -> None:
        if environ is not None and environment is not None:
            raise TypeError("provide only one of environ or environment")
        if max_output_bytes <= 0 or max_operator_output_bytes <= 0:
            raise ValueError("max_output_bytes must be positive")
        base_environment = environment if environment is not None else environ
        self.executable = Path(executable)
        self.workspace = Path(workspace)
        self.timeout_seconds = timeout_seconds
        self.max_output_bytes = int(max_output_bytes)
        self.max_operator_output_bytes = int(max_operator_output_bytes)
        self._environment = prepare_runtime_environment(
            os.environ if base_environment is None else base_environment
        )
        self.last_diagnostics = ""

    def invoke(self, capability: str, arguments: dict[str, object], *, execution_observer=None, execution_lease=None) -> dict[str, object]:
        queue = source_execution_queue()
        resource = str(self.workspace.resolve())
        if execution_lease is not None:
            with queue.borrow(execution_lease, resource=resource) as receipt:
                return self._invoke_protocol(capability, arguments,
                    execution_observer=lambda phase: queue.record(receipt, phase, provenance='authority_process'))
        task_id = 'workspace-' + sha256(resource.encode()).hexdigest()[:32]
        root = Path(os.environ.get('CAPSTONE_DOMAIN_EXECUTION_RECEIPTS_ROOT') or self.workspace)
        receipt = queue.receipt(task_id=task_id, call_id='invoke-' + uuid4().hex,
            observer=execution_receipt_writer(root, task_id))
        def observe(phase):
            queue.record(receipt, phase, provenance='authority_process')
            if execution_observer is not None:
                execution_observer(phase)
        with queue.acquire(receipt, resource=resource, read_only=False):
            return self._invoke_protocol(capability, arguments, execution_observer=observe)

    def _invoke_protocol(self, capability: str, arguments: dict[str, object], *, execution_observer=None) -> dict[str, object]:
        request_id = f"sim-{uuid4().hex}"
        request = {
            "protocol": "grid-capability",
            "protocol_version": "1.0",
            "request_id": request_id,
            "capability": capability,
            "arguments": arguments,
        }
        request_bytes = (json.dumps(request, separators=(",", ":")) + "\n").encode("utf-8")
        self.last_diagnostics = ""
        output_limit = self.max_operator_output_bytes if capability == "operator.diagram.get" else self.max_output_bytes
        returncode, stdout, stderr, exceeded = self._run_bounded(request_bytes, output_limit=output_limit, execution_observer=execution_observer)
        self.last_diagnostics = stderr[:4096].decode("utf-8", errors="ignore")
        if exceeded:
            raise GridctlClientError("Grid simulator process output limit exceeded")
        try:
            lines = stdout.decode("utf-8").splitlines()
        except UnicodeDecodeError as exc:
            raise GridctlClientError("Grid simulator returned invalid UTF-8 stdout") from exc
        if len(lines) != 1:
            raise GridctlClientError("Grid simulator returned an invalid stdout protocol")
        try:
            response = json.loads(lines[0])
        except json.JSONDecodeError as exc:
            raise GridctlClientError("Grid simulator returned non-JSON stdout") from exc
        if not isinstance(response, dict):
            raise GridctlClientError("Grid simulator response does not match its request")
        if (
            response.get("protocol") != "grid-capability"
            or response.get("protocol_version") != "1.0"
            or response.get("request_id") != request_id
        ):
            raise GridctlClientError("Grid simulator response does not match its request")
        if response.get("ok") is not True:
            error = response.get("error") or {}
            if isinstance(error, dict):
                raise SimulatorCapabilityError(error)
            raise SimulatorOperationError("Grid simulator operation failed")
        if returncode != 0:
            raise GridctlClientError("Grid simulator process exited unsuccessfully")
        result = response.get("result")
        if not isinstance(result, dict):
            raise GridctlClientError("Grid simulator response has no result object")
        return result

    def _run_bounded(self, request_bytes: bytes, *, output_limit: int, execution_observer=None) -> tuple[int, bytes, bytes, bool]:
        try:
            process = subprocess.Popen(
                [str(self.executable), "request", "--workspace", str(self.workspace)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                env=self._environment,
            )
        except OSError as exc:
            raise GridctlClientError("Grid simulator process could not complete") from exc

        try:
            return self._collect_bounded(process, request_bytes, output_limit=output_limit,
                execution_observer=execution_observer)
        finally:
            # This guard starts immediately after Popen. Observer and thread
            # startup failures must also stop and reap the process.
            if process.poll() is None:
                process.kill()
                process.wait()
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None:
                    stream.close()
            if execution_observer is not None:
                execution_observer('execution_ended')

    def _collect_bounded(self, process, request_bytes, *, output_limit, execution_observer):
        if execution_observer is not None:
            execution_observer('execution_started')

        stdout_chunks: list[bytes] = []
        stderr_chunks: list[bytes] = []
        output_lock = threading.Lock()
        output_bytes = 0
        exceeded = threading.Event()

        def read_stream(stream: BinaryIO, chunks: list[bytes]) -> None:
            nonlocal output_bytes
            while data := stream.read(8192):
                with output_lock:
                    remaining = output_limit - output_bytes
                    if remaining > 0:
                        accepted = data[:remaining]
                        chunks.append(accepted)
                        output_bytes += len(accepted)
                    if len(data) > remaining:
                        exceeded.set()
                        try:
                            process.kill()
                        except OSError:
                            pass
                        break

        def write_request() -> None:
            assert process.stdin is not None
            try:
                process.stdin.write(request_bytes)
                process.stdin.flush()
            except OSError:
                pass
            finally:
                process.stdin.close()

        assert process.stdout is not None and process.stderr is not None
        threads = [
            threading.Thread(target=read_stream, args=(process.stdout, stdout_chunks)),
            threading.Thread(target=read_stream, args=(process.stderr, stderr_chunks)),
            threading.Thread(target=write_request),
        ]
        try:
            for thread in threads:
                thread.start()
            returncode = process.wait(timeout=self.timeout_seconds)
        except subprocess.TimeoutExpired as exc:
            process.kill()
            process.wait()
            raise GridctlClientError("Grid simulator process could not complete") from exc
        finally:
            # A caller interruption must not return its lease while the child lives.
            if process.poll() is None:
                process.kill()
                process.wait()
            for thread in threads:
                if thread.ident is not None:
                    thread.join()
            process.stdout.close()
            process.stderr.close()
        return returncode, b"".join(stdout_chunks), b"".join(stderr_chunks), exceeded.is_set()

    def call(self, capability: str, arguments: dict[str, object]) -> dict[str, object]:
        return self.invoke(capability, arguments)
