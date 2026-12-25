"""
Install and test a generated package in a throwaway container.

The code was written by a model, so it never runs on this computer directly. The
container gets no folders, no keys and no privileges. It has a network only while the
declared dependencies are downloaded, and only ready-made wheels are, since building
one would run code from it.
"""

from __future__ import annotations

import hashlib
import io
import re
import subprocess
import tarfile
import threading
import tomllib
import uuid
from dataclasses import dataclass
from typing import Literal

from paipi.logger import llm_logger

_DOCKERFILE = """\
FROM python:3.13-slim
RUN pip install --no-cache-dir pytest hatchling setuptools wheel
RUN useradd --create-home tester && mkdir /work && chown tester /work
USER tester
WORKDIR /work
"""
_IMAGE = "paipi-tester:" + hashlib.sha256(_DOCKERFILE.encode()).hexdigest()[:12]
_build_lock = threading.Lock()

Status = Literal["passed", "failed", "skipped"]


@dataclass(frozen=True)
class TestReport:
    """What happened, and enough output to act on."""

    __test__ = False  # Not a test, whatever pytest thinks of the name.

    status: Status
    detail: str = ""


def _docker(
    *args: str, timeout: float, stdin: bytes | None = None
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["docker", *args],
        input=stdin,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=timeout,
        check=False,
    )


def _text(result: subprocess.CompletedProcess[bytes], limit: int = 4000) -> str:
    text = result.stdout.decode("utf-8", "replace").strip()
    return text if len(text) <= limit else "...\n" + text[-limit:]


def _ready() -> str | None:
    """Make sure the image exists. Returns why not, if it cannot."""
    try:
        if _docker("version", timeout=15).returncode:
            return "Docker is not running"
        with _build_lock:
            if _docker("image", "inspect", _IMAGE, timeout=15).returncode:
                built = _docker(
                    "build", "-t", _IMAGE, "-", timeout=600, stdin=_DOCKERFILE.encode()
                )
                if built.returncode:
                    return "the test image could not be built"
    except FileNotFoundError:
        return "Docker is not installed"
    except subprocess.TimeoutExpired:
        return "Docker did not answer in time"
    return None


def _tar(files: dict[str, str]) -> bytes:
    with io.BytesIO() as buffer:
        with tarfile.open(fileobj=buffer, mode="w") as archive:
            for path, text in files.items():
                data = text.encode()
                info = tarfile.TarInfo(path)
                info.size = len(data)
                info.mode = 0o644
                archive.addfile(info, io.BytesIO(data))
        return buffer.getvalue()


def _dependencies(files: dict[str, str]) -> list[str]:
    """Return the declared dependencies that are plain names and versions."""
    project = tomllib.loads(files["pyproject.toml"]).get("project", {})
    declared = project.get("dependencies") or []
    # No options and no URLs: these go on pip's command line.
    return [
        d
        for d in declared
        if isinstance(d, str) and re.match(r"[A-Za-z0-9]", d) and "@" not in d
    ]


def run_tests(files: dict[str, str]) -> TestReport:
    """Install the package and run its tests. Files must have been checked already."""
    if not any(re.search(r"(^|/)test_[^/]*\.py$|_test\.py$", path) for path in files):
        return TestReport("failed", "There are no pytest tests in tests/test_*.py.")
    if reason := _ready():
        llm_logger.info("Generated tests were not run: %s", reason)
        return TestReport("skipped", reason)

    name = f"paipi-test-{uuid.uuid4().hex[:12]}"
    try:
        started = _docker(
            *("run", "--detach", "--rm", "--name", name),
            *("--memory", "512m", "--cpus", "2", "--pids-limit", "256"),
            *("--cap-drop", "ALL", "--security-opt", "no-new-privileges"),
            # Ends by itself if this process dies.
            *(_IMAGE, "sleep", "300"),
            timeout=60,
        )
        if started.returncode:
            return TestReport("skipped", "the test container did not start")

        def inside(*command: str, timeout: float = 90) -> tuple[bool, str]:
            result = _docker("exec", name, *command, timeout=timeout)
            return result.returncode == 0, _text(result)

        pip = ("python", "-m", "pip", "install", "--user", "--quiet")
        if dependencies := _dependencies(files):
            ok, output = inside(*pip, "--only-binary", ":all:", "--", *dependencies)
            if not ok:
                return TestReport(
                    "failed", f"Its dependencies could not be installed:\n{output}"
                )
        # From here on the generated code runs, so it gets no network.
        cut = _docker("network", "disconnect", "bridge", name, timeout=30)
        if cut.returncode:
            return TestReport("skipped", "the network could not be turned off")

        copied = _docker(
            *("exec", "-i", name, "tar", "-x", "-C", "/work"),
            timeout=30,
            stdin=_tar(files),
        )
        if copied.returncode:
            return TestReport("skipped", "the files could not be copied")
        ok, output = inside(*pip, "--no-deps", "--no-build-isolation", ".")
        if not ok:
            return TestReport("failed", f"pip install . fails:\n{output}")
        ok, output = inside(
            *("python", "-m", "pytest", "-q", "--tb=short", "-p", "no:cacheprovider"),
            timeout=60,
        )
        return TestReport("passed" if ok else "failed", output)
    except subprocess.TimeoutExpired:
        return TestReport("failed", "The tests did not finish within a minute.")
    finally:
        try:
            _docker("rm", "--force", name, timeout=30)
        except subprocess.TimeoutExpired:
            llm_logger.warning("Could not remove container %s", name)
