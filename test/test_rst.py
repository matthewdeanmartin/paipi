import pytest

from paipi.rst import is_rst, rst_to_html

RST = """Title
=====

.. image:: https://example.com/a.png

See `the docs <https://example.com>`_.
"""


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (RST, True),
        ("# Title\n\n[a](https://example.com)\n", False),
        ("Plain words.", False),
        ("Title\n===\n\n```rst\n.. note::\n```\n", False),
    ],
)
def test_tells_rst_from_markdown(text, expected):
    assert is_rst(text) is expected


def test_renders_links_and_images():
    html = rst_to_html(RST)
    assert 'href="https://example.com"' in html
    assert "<img" in html


def test_does_not_read_files_or_pass_raw_html_on():
    html = rst_to_html(
        ".. include:: pyproject.toml\n\n.. raw:: html\n\n   <script>x</script>\n"
    )
    assert "<script>" not in html
    assert "hatchling" not in html
