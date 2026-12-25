import io
import zipfile
from unittest.mock import MagicMock

import pytest

from paipi.coder.direct import (
    PackageGenerationError,
    find_problems,
    generate_package_zip,
    parse_files,
)
from paipi.coder.sandbox import TestReport, _dependencies, run_tests

GOOD = """=== FILE: pyproject.toml ===
[project]
name = "x"
=== FILE: src/x/__init__.py ===
```python
def f():
    return 1
```
=== END ==="""


def generate(*answers, reports=None):
    client = MagicMock()
    client.create_chat_completion.side_effect = [
        MagicMock(content=a, model_used="a/b") for a in answers
    ]
    test = MagicMock(side_effect=reports or [TestReport("passed")])
    package = generate_package_zip(
        client,
        name="x",
        description="",
        readme="# x",
        python_version="3.11",
        test=test,
    )
    return client, zipfile.ZipFile(io.BytesIO(package.zip_bytes)), package


def test_writes_a_zip_without_fences():
    _, archive, package = generate(GOOD)
    assert archive.read("src/x/__init__.py") == b"def f():\n    return 1\n"
    assert package.model_used == "a/b"


def test_asks_once_more_when_the_code_does_not_parse():
    client, archive, _ = generate(GOOD.replace("def f()", "def f("), GOOD)
    assert "src/x/__init__.py" in archive.namelist()
    retry = client.create_chat_completion.call_args.kwargs["messages"][-1]["content"]
    assert "does not parse" in retry


def test_gives_up_after_the_last_try():
    with pytest.raises(PackageGenerationError, match="no code"):
        generate("nothing", "still nothing", "nothing again")


@pytest.mark.parametrize("path", ["../x.py", "/etc/x.py", "C:/x.py", "a\\b.py"])
def test_refuses_paths_outside_the_package(path):
    with pytest.raises(PackageGenerationError, match="unsafe"):
        parse_files(f"=== FILE: {path} ===\nx\n=== END ===")


def test_empty_modules_are_not_a_package():
    files = {"pyproject.toml": '[project]\nname = "x"', "x/__init__.py": ""}
    assert find_problems(files) == ["there is no code outside tests/"]


def test_failing_tests_go_back_to_the_model():
    client, _, package = generate(
        GOOD,
        GOOD,
        reports=[TestReport("failed", "assert 1 == 2"), TestReport("passed")],
    )
    retry = client.create_chat_completion.call_args.kwargs["messages"][-1]["content"]
    assert "assert 1 == 2" in retry
    assert package.tests.status == "passed"


def test_a_package_that_keeps_failing_is_returned_and_marked():
    _, archive, package = generate(
        GOOD, GOOD, GOOD, reports=[TestReport("failed", "no")] * 3
    )
    assert package.tests.status == "failed"
    assert archive.namelist()


def test_without_docker_the_tests_are_skipped(monkeypatch):
    monkeypatch.setattr("paipi.coder.sandbox._ready", lambda: "no Docker")
    files = {"tests/test_x.py": "def test(): pass"}
    assert run_tests(files) == TestReport("skipped", "no Docker")


def test_a_package_without_tests_fails():
    assert run_tests({"src/x.py": ""}).status == "failed"


def test_only_plain_dependencies_reach_pip():
    toml = """[project]
dependencies = ["rich>=13", "-e .", "--index-url=x", "x @ https://example.com/x.whl"]
"""
    assert _dependencies({"pyproject.toml": toml}) == ["rich>=13"]


def test_a_forgotten_end_marker_is_fine_unless_the_answer_was_cut_short():
    answer = GOOD.removesuffix("=== END ===")
    assert "src/x/__init__.py" in parse_files(answer)
    with pytest.raises(PackageGenerationError, match="cut short"):
        parse_files(answer, complete=False)
