from __future__ import annotations

import re

from .text import canonical_text


HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+")
LIST_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
ESCAPED_MARKDOWN_RE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|])")
LEADING_MARKDOWN_RE = re.compile(r"^(\s*)((?:#{1,6}\s+)|(?:[-*+]\s+)|(?:\d+[.)]\s+))")
IMAGE_RE = re.compile(r"^\s*!\[[^\]]*\]\([^)]+\)\s*$")


def escape_table_cell(text: str) -> str:
    return text.replace("\\", "\\\\").replace("|", "\\|").replace("\n", "<br>")


def escape_plain_markdown_line(text: str) -> str:
    escaped = text.replace("\\", "\\\\")
    return LEADING_MARKDOWN_RE.sub(_escape_leading_marker, escaped, count=1)


def tabular_text_to_markdown(text: str) -> str:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[str] = []
    table_rows: list[list[str]] = []

    def flush_table() -> None:
        if not table_rows:
            return
        width = max(len(row) for row in table_rows)
        normalized_rows = [row + [""] * (width - len(row)) for row in table_rows]
        header = "| " + " | ".join(escape_table_cell(cell.strip()) for cell in normalized_rows[0]) + " |"
        separator = "| " + " | ".join(["---"] * width) + " |"
        body = [
            "| " + " | ".join(escape_table_cell(cell.strip()) for cell in row) + " |"
            for row in normalized_rows[1:]
        ]
        blocks.append("\n".join([header, separator, *body]))
        table_rows.clear()

    for line in lines:
        if "\t" in line and line.strip():
            table_rows.append(line.split("\t"))
            continue
        flush_table()
        blocks.append(escape_plain_markdown_line(line))

    flush_table()
    return "\n".join(blocks).rstrip() + "\n"


def markdown_to_plain_text(markdown: str) -> str:
    lines: list[str] = []
    for raw_line in markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw_line.strip()
        if not line:
            lines.append("")
            continue
        if IMAGE_RE.match(line):
            continue
        if _is_table_separator(line):
            continue
        if line.startswith("|") and line.endswith("|"):
            cells = [cell.strip().replace("\\|", "|").replace("<br>", "\n") for cell in line[1:-1].split("|")]
            lines.append("\t".join(cells))
            continue
        line = HEADING_RE.sub("", line)
        line = LIST_RE.sub("", line)
        lines.append(unescape_markdown_text(line))
    return canonical_text("\n".join(lines))


def unescape_markdown_text(text: str) -> str:
    return ESCAPED_MARKDOWN_RE.sub(r"\1", text)


def _escape_leading_marker(match: re.Match[str]) -> str:
    prefix = match.group(1)
    marker = match.group(2)
    if marker[0].isdigit():
        return prefix + marker.replace(".", r"\.", 1).replace(")", r"\)", 1)
    return prefix + "\\" + marker


def _is_table_separator(line: str) -> bool:
    if not (line.startswith("|") and line.endswith("|")):
        return False
    body = line.strip("|").strip()
    return bool(body) and all(set(cell.strip()) <= {"-", ":"} for cell in body.split("|"))
