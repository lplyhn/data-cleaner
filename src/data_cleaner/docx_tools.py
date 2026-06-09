from __future__ import annotations

import zipfile
from dataclasses import dataclass
from pathlib import Path

from docx import Document
from docx.document import Document as DocumentType
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from docx.table import Table
from docx.text.paragraph import Paragraph

from .ai import AIProofreader, ImageTextExtractor, ProofreadResult
from .markdown import escape_plain_markdown_line, escape_table_cell, markdown_to_plain_text
from .media import ImageAsset, extract_zip_image_assets, image_asset_blocks
from .text import compare_texts, normalize_text_characters


@dataclass(frozen=True)
class FormatOptions:
    font_name: str = "宋体"
    font_size_pt: float = 12
    space_before_pt: float = 0
    space_after_pt: float = 0
    line_spacing: float = 1.5
    character_spacing_twips: int = 0
    width: str = "half"


@dataclass(frozen=True)
class VerificationResult:
    ok: bool
    message: str


def normalize_docx(input_path: Path, output_path: Path, options: FormatOptions | None = None) -> Path:
    options = options or FormatOptions()
    document = Document(str(input_path))

    for paragraph in iter_paragraphs(document):
        _normalize_paragraph(paragraph, options)
        for run in paragraph.runs:
            run.text = normalize_text_characters(run.text, width=options.width)
            _normalize_run(run, options)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(output_path))
    return output_path


def proofread_docx(input_path: Path, output_path: Path, proofreader: AIProofreader) -> list[str]:
    document = Document(str(input_path))
    changes: list[str] = []

    for paragraph in iter_paragraphs(document):
        original = paragraph.text
        if not original.strip():
            continue
        result = proofreader.proofread(original)
        if result.corrected_text != original:
            set_paragraph_text(paragraph, result.corrected_text)
            changes.extend(_format_changes(original, result))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    document.save(str(output_path))
    return changes


def convert_docx_to_markdown(
    input_path: Path,
    output_path: Path,
    image_assets: list[ImageAsset] | None = None,
) -> Path:
    markdown = docx_to_markdown(input_path, image_assets=image_assets)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(markdown, encoding="utf-8")
    return output_path


def docx_to_markdown(
    input_path: Path,
    image_texts: list[str] | None = None,
    image_assets: list[ImageAsset] | None = None,
) -> str:
    document = Document(str(input_path))
    blocks: list[str] = []

    for block in iter_blocks(document):
        if isinstance(block, Paragraph):
            text = block.text.strip()
            if not text:
                blocks.append("")
                continue
            style_name = block.style.name if block.style is not None else ""
            level = _heading_level(style_name)
            if level:
                blocks.append(f"{'#' * level} {text}")
            elif _is_list_paragraph(block):
                blocks.append(f"- {text}")
            else:
                blocks.append(escape_plain_markdown_line(text))
        elif isinstance(block, Table):
            blocks.append(_table_to_markdown(block))

    blocks.extend(image_text_blocks(image_texts or []))
    blocks.extend(image_asset_blocks(image_assets or []))
    return "\n".join(blocks).rstrip() + "\n"


def image_text_blocks(image_texts: list[str]) -> list[str]:
    blocks: list[str] = []
    for index, text in enumerate(image_texts, start=1):
        if not text.strip():
            continue
        blocks.append(f"图片文字 {index}")
        blocks.extend(escape_plain_markdown_line(line) for line in text.strip().splitlines())
    return blocks


def extract_docx_image_texts(input_path: Path, extractor: ImageTextExtractor) -> list[str]:
    image_texts: list[str] = []
    with zipfile.ZipFile(input_path) as archive:
        for name in sorted(archive.namelist()):
            if not name.startswith("word/media/") or name.endswith("/"):
                continue
            suffix = Path(name).suffix.lower()
            mime_type = image_mime_type(suffix)
            if mime_type is None:
                continue
            text = extractor.extract_text(archive.read(name), mime_type=mime_type)
            if text.strip():
                image_texts.append(text.strip())
    return image_texts


def extract_docx_image_assets(input_path: Path, output_dir: Path, filename_prefix: str) -> list[ImageAsset]:
    return extract_zip_image_assets(input_path, "word/media/", output_dir, "assets", filename_prefix)


def docx_source_text_with_images(input_path: Path, image_texts: list[str]) -> str:
    parts = [extract_docx_text(input_path).rstrip()]
    for index, text in enumerate(image_texts, start=1):
        if text.strip():
            parts.append(f"图片文字 {index}\n{text.strip()}")
    return "\n\n".join(part for part in parts if part)


def verify_docx_markdown(docx_path: Path, markdown_path: Path) -> VerificationResult:
    source_text = extract_docx_text(docx_path)
    markdown_text = markdown_to_plain_text(markdown_path.read_text(encoding="utf-8"))
    ok, message = compare_texts(source_text, markdown_text)
    return VerificationResult(ok=ok, message=message or "文本一致")


def extract_docx_text(input_path: Path) -> str:
    document = Document(str(input_path))
    lines: list[str] = []
    for block in iter_blocks(document):
        if isinstance(block, Paragraph):
            lines.append(block.text)
        elif isinstance(block, Table):
            for row in block.rows:
                lines.append("\t".join(cell.text.replace("\n", " ").strip() for cell in row.cells))
    return "\n".join(lines)


def iter_blocks(document: DocumentType):
    body = document.element.body
    for child in body.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, document)
        elif child.tag == qn("w:tbl"):
            yield Table(child, document)


def iter_paragraphs(document: DocumentType):
    for paragraph in document.paragraphs:
        yield paragraph
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    yield paragraph


def set_paragraph_text(paragraph: Paragraph, text: str) -> None:
    paragraph.clear()
    paragraph.add_run(text)


def _normalize_paragraph(paragraph: Paragraph, options: FormatOptions) -> None:
    paragraph_format = paragraph.paragraph_format
    paragraph_format.space_before = Pt(options.space_before_pt)
    paragraph_format.space_after = Pt(options.space_after_pt)
    paragraph_format.line_spacing = options.line_spacing


def _normalize_run(run, options: FormatOptions) -> None:
    run.font.name = options.font_name
    run.font.size = Pt(options.font_size_pt)
    run._element.rPr.rFonts.set(qn("w:eastAsia"), options.font_name)
    spacing = run._element.rPr.find(qn("w:spacing"))
    if spacing is None:
        spacing = OxmlElement("w:spacing")
        run._element.rPr.append(spacing)
    spacing.set(qn("w:val"), str(options.character_spacing_twips))


def _heading_level(style_name: str) -> int | None:
    if style_name.startswith("Heading "):
        suffix = style_name.removeprefix("Heading ")
        return int(suffix) if suffix.isdigit() else None
    if style_name.startswith("标题 "):
        suffix = style_name.removeprefix("标题 ")
        return int(suffix) if suffix.isdigit() else None
    return None


def _is_list_paragraph(paragraph: Paragraph) -> bool:
    paragraph_properties = paragraph._p.pPr
    return paragraph_properties is not None and paragraph_properties.numPr is not None


def _table_to_markdown(table: Table) -> str:
    rows = table.rows
    if not rows:
        return ""
    rendered_rows: list[list[str]] = [
        [escape_table_cell(cell.text.replace("\n", " ").strip()) for cell in row.cells]
        for row in rows
    ]
    width = max(len(row) for row in rendered_rows)
    rendered_rows = [row + [""] * (width - len(row)) for row in rendered_rows]
    header = "| " + " | ".join(rendered_rows[0]) + " |"
    separator = "| " + " | ".join(["---"] * width) + " |"
    body = ["| " + " | ".join(row) + " |" for row in rendered_rows[1:]]
    return "\n".join([header, separator, *body])


def _format_changes(original: str, result: ProofreadResult) -> list[str]:
    if result.changes:
        return result.changes
    return [f"{original} -> {result.corrected_text}"]


def image_mime_type(suffix: str) -> str | None:
    return {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".gif": "image/gif",
        ".bmp": "image/bmp",
        ".webp": "image/webp",
        ".tif": "image/tiff",
        ".tiff": "image/tiff",
    }.get(suffix)
