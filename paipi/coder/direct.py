"""
Generate a small library by asking the model for its files.

Nothing the model writes is run on this computer. The files are parsed here, their
tests run in a container if there is Docker, and the model gets to fix what fails.
"""

from __future__ import annotations

import ast
import io
import re
import tomllib
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import PurePosixPath

from paipi.client_base import OpenRouterClientBase
from paipi.coder.sandbox import TestReport, run_tests
from paipi.logger import llm_logger

_FILE_RE = re.compile(r"^=== FILE: (.+?) ===[ \t]*$", re.MULTILINE)
_END_RE = re.compile(r"^=== END ===[ \t]*$", re.MULTILINE)

_SYSTEM = (
    "You are a senior Python developer who writes small, complete libraries. "
    "You answer only with files, in exactly the format asked for."
)

_FORMAT = """\
Answer with every file in this format and nothing else, no code fences around files:

=== FILE: pyproject.toml ===
<content>
=== FILE: src/some_module/__init__.py ===
<content>
=== END ==="""


_ATTEMPTS = 3


class PackageGenerationError(RuntimeError):
    """The model did not produce a usable package."""


@dataclass(frozen=True)
class GeneratedPackage:
    """A package that parses, and how its own tests went."""

    zip_bytes: bytes
    model_used: str
    tests: TestReport


def _prompt(name: str, description: str, readme: str, python_version: str) -> str:
    return f"""Write the Python library "{name}" that this README describes.

{description}

<readme>
{readme}
</readme>

- Never make up an author, an email address or a URL. Leave those fields out.
- Everything the README shows must really work. No stubs, no TODOs, no placeholders.
- Prefer the standard library. Declare any dependency in pyproject.toml.
- Use a src/ layout with type hints, and put short pytest tests in tests/.
- The tests run offline, on Linux, with only pytest and your dependencies installed.
- Include pyproject.toml (hatchling, requires-python >={python_version}) and README.md.

{_FORMAT}"""


def parse_files(content: str, complete: bool = True) -> dict[str, str]:
    """
    Split an answer into files. Raises if it is cut short or names odd paths.

    Models forget the END marker, which only matters if the answer is incomplete.
    """
    end = None
    for end in _END_RE.finditer(content):
        pass
    if end is None and not complete:
        raise PackageGenerationError(
            "the answer was cut short, so make the package smaller"
        )
    body = content[: end.start()] if end else content
    marks = list(_FILE_RE.finditer(body))
    files: dict[str, str] = {}
    for mark, following in zip(marks, [*marks[1:], None], strict=False):
        raw = mark.group(1).strip().strip("`")
        path = PurePosixPath(raw)
        if path.is_absolute() or ".." in path.parts or "\\" in raw or ":" in raw:
            raise PackageGenerationError(f"unsafe file path {raw!r}")
        text = body[mark.end() : following.start() if following else None].strip("\n")
        # Some models fence each file no matter what they are told.
        if text.startswith("```") and text.rstrip().endswith("```"):
            text = text.partition("\n")[2].rstrip()[:-3].rstrip("\n")
        files[str(path)] = text + "\n" if text.strip() else ""
    return files


def find_problems(files: dict[str, str]) -> list[str]:
    """Say what is wrong with a package, without running any of it."""
    problems: list[str] = []
    if "pyproject.toml" not in files:
        problems.append("pyproject.toml is missing")
    else:
        try:
            project = tomllib.loads(files["pyproject.toml"])
            if not project.get("project", {}).get("name"):
                problems.append("pyproject.toml has no project name")
        except tomllib.TOMLDecodeError as e:
            problems.append(f"pyproject.toml is not valid TOML: {e}")

    has_code = False
    for path, text in files.items():
        if not path.endswith(".py"):
            continue
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError) as e:
            problems.append(f"{path} does not parse: {e}")
            continue
        if not path.startswith("tests/"):
            has_code = has_code or any(
                isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
                for node in ast.walk(tree)
            )
    if not has_code:
        problems.append("there is no code outside tests/")
    return problems


def _zip(files: dict[str, str]) -> bytes:
    with io.BytesIO() as buffer:
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for path, text in files.items():
                archive.writestr(path, text)
        return buffer.getvalue()


def generate_package_zip(
    client: OpenRouterClientBase,
    *,
    name: str,
    description: str,
    readme: str,
    python_version: str,
    model: str | None = None,
    test: Callable[[dict[str, str]], TestReport] = run_tests,
) -> GeneratedPackage:
    """
    Write a package, and let the model fix it while something is wrong.

    A package whose tests still fail is returned and marked as such, since it is a
    start for whoever wanted it. One that does not even parse is an error.
    """
    messages = [
        {"role": "system", "content": _SYSTEM},
        {
            "role": "user",
            "content": _prompt(name, description, readme, python_version),
        },
    ]
    problems: list[str] = []
    best: GeneratedPackage | None = None
    for _attempt in range(_ATTEMPTS):
        response = client.create_chat_completion(
            messages=messages,
            temperature=0.2,
            max_tokens=32000,
            preferred_model=model,
            reasoning_effort="medium",
        )
        try:
            files = parse_files(response.content, response.complete)
            problems = find_problems(files)
        except PackageGenerationError as e:
            problems = [str(e)]
        else:
            if not problems:
                report = test(files)
                best = GeneratedPackage(_zip(files), response.model_used, report)
                if report.status != "failed":
                    return best
                problems = [report.detail]
        llm_logger.warning(
            "Package %s from %s: %s", name, response.model_used, problems
        )
        messages = [
            *messages[:2],
            {"role": "assistant", "content": response.content or "(empty)"},
            {
                "role": "user",
                "content": "That does not work:\n- "
                + "\n- ".join(problems)
                + f"\n\nSend the whole package again, fixed.\n\n{_FORMAT}",
            },
        ]
    if best:
        return best
    raise PackageGenerationError(
        f"{response.model_used} did not produce a working package: "
        + "; ".join(problems[:3])
    )
