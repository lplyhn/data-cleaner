from __future__ import annotations

import re
import unicodedata


FULLWIDTH_ASCII_START = 0xFF01
FULLWIDTH_ASCII_END = 0xFF5E
ASCII_OFFSET = 0xFEE0


def normalize_width(text: str, mode: str = "half") -> str:
    if mode == "keep":
        return text
    if mode != "half":
        raise ValueError("width mode must be 'half' or 'keep'")

    chars: list[str] = []
    for char in text:
        codepoint = ord(char)
        if char == "\u3000":
            chars.append(" ")
        elif FULLWIDTH_ASCII_START <= codepoint <= FULLWIDTH_ASCII_END:
            chars.append(chr(codepoint - ASCII_OFFSET))
        else:
            chars.append(char)
    return "".join(chars)


def normalize_text_characters(text: str, width: str = "half") -> str:
    normalized = unicodedata.normalize("NFC", text)
    normalized = normalize_width(normalized, mode=width)
    normalized = normalized.replace("\u00a0", " ")
    return normalized


def canonical_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+$", "", line) for line in text.split("\n")]
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines)


def compare_texts(source: str, converted: str) -> tuple[bool, str]:
    source_canonical = canonical_text(source)
    converted_canonical = canonical_text(converted)
    if source_canonical == converted_canonical:
        return True, ""

    source_lines = source_canonical.split("\n")
    converted_lines = converted_canonical.split("\n")
    max_length = max(len(source_lines), len(converted_lines))
    for index in range(max_length):
        source_line = source_lines[index] if index < len(source_lines) else "<缺失>"
        converted_line = converted_lines[index] if index < len(converted_lines) else "<缺失>"
        if source_line != converted_line:
            return (
                False,
                f"第 {index + 1} 行不同：源文本={source_line!r}，转换后={converted_line!r}",
            )
    return False, "文本不同，但未定位到具体行"
