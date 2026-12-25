"""Render the READMEs on PyPI that are reStructuredText and not Markdown."""

from __future__ import annotations

import re

from docutils.core import publish_parts

_SIGNS = re.compile(
    r"^\.\. (?:[\w-]+::|_[^:\n]+:|\|[^|\n]+\|)"  # directives, targets, substitutions
    r"|^::$|\S::\n\n[ \t]+\S"  # literal blocks
    r"|`[^`\n]+ <[^>\n]+>`_"  # links
    r"|:(?:ref|doc|class|func|mod|rfc|pep):`",
    re.MULTILINE,
)
_FENCE = re.compile(r"^(?:```|~~~).*?^(?:```|~~~)", re.MULTILINE | re.DOTALL)
_MARKDOWN = re.compile(r"^#{1,4} \S|\]\(https?://", re.MULTILINE)


def is_rst(text: str) -> bool:
    """Guess the format, since only the text was kept."""
    prose = _FENCE.sub("", text)
    return bool(_SIGNS.search(prose)) and not _MARKDOWN.search(prose)


def rst_to_html(text: str) -> str:
    """Render without reading files or passing raw HTML on. Still sanitize it."""
    parts = publish_parts(
        text,
        writer="html5",
        settings_overrides={
            "file_insertion_enabled": False,
            "raw_enabled": False,
            "_disable_config": True,
            "report_level": 5,  # Leave out complaints about the README.
            "halt_level": 6,
            "initial_header_level": 2,
            "syntax_highlight": "none",
            "embed_stylesheet": False,
        },
    )
    return str(parts["html_body"])
