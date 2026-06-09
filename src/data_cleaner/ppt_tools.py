from __future__ import annotations

import zipfile
from dataclasses import dataclass
from pathlib import Path

from pptx import Presentation

from .ai import AIProofreader, ImageTextExtractor, ProofreadResult
from .docx_tools import image_mime_type
from .markdown import escape_plain_markdown_line, markdown_to_plain_text, tabular_text_to_markdown
from .media import ImageAsset, extract_zip_image_assets, image_asset_blocks
from .text import compare_texts


@dataclass(frozen=True)
class PptExtractionResult:
    text: str
    slides: int
    image_texts: list[str]


@dataclass(frozen=True)
class PptProcessResult:
    markdown_path: Path
    changes: list[str]
    extracted_text: str
    verification_ok: bool | None
    verification_message: str
    image_texts: int
    images: int
    slides: int


def process_pptx_to_markdown(
    input_path: Path,
    output_path: Path,
    proofreader: AIProofreader,
    verify: bool = True,
    image_text_extractor: ImageTextExtractor | None = None,
    image_output_dir: Path | None = None,
    image_filename_prefix: str | None = None,
) -> PptProcessResult:
    extraction = extract_pptx_text(input_path, image_text_extractor=image_text_extractor)
    image_assets = (
        extract_pptx_image_assets(input_path, image_output_dir, image_filename_prefix or input_path.stem)
        if image_output_dir is not None
        else []
    )
    source_text = ppt_source_text_with_images(extraction.text, extraction.image_texts)
    corrected_text, changes = proofread_plain_text(source_text, proofreader)
    markdown = plain_text_to_markdown(corrected_text)
    markdown = append_image_assets(markdown, image_assets)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(markdown, encoding="utf-8")

    verification_ok = None
    verification_message = ""
    if verify:
        ok, message = compare_texts(corrected_text, markdown_to_plain_text(markdown))
        verification_ok = ok
        verification_message = message or "文本一致"

    return PptProcessResult(
        markdown_path=output_path,
        changes=changes,
        extracted_text=corrected_text,
        verification_ok=verification_ok,
        verification_message=verification_message,
        image_texts=len(extraction.image_texts),
        images=len(image_assets),
        slides=extraction.slides,
    )


def extract_pptx_text(input_path: Path, image_text_extractor: ImageTextExtractor | None = None) -> PptExtractionResult:
    presentation = Presentation(str(input_path))
    slide_blocks: list[str] = []
    for slide_index, slide in enumerate(presentation.slides, start=1):
        lines = [f"幻灯片 {slide_index}"]
        for shape in sorted(slide.shapes, key=lambda item: (int(item.top), int(item.left))):
            shape_text = shape_to_text(shape)
            if shape_text:
                lines.append(shape_text)
        slide_blocks.append("\n".join(lines).strip())

    image_texts = extract_pptx_image_texts(input_path, image_text_extractor) if image_text_extractor else []
    return PptExtractionResult(
        text="\n\n".join(block for block in slide_blocks if block).strip(),
        slides=len(presentation.slides),
        image_texts=image_texts,
    )


def shape_to_text(shape) -> str:
    if getattr(shape, "has_table", False):
        rows: list[str] = []
        for row in shape.table.rows:
            rows.append("\t".join(cell.text.strip() for cell in row.cells))
        return "\n".join(row for row in rows if row.strip())
    if getattr(shape, "has_text_frame", False):
        paragraphs = [paragraph.text.strip() for paragraph in shape.text_frame.paragraphs]
        return "\n".join(text for text in paragraphs if text)
    return ""


def extract_pptx_image_texts(input_path: Path, extractor: ImageTextExtractor) -> list[str]:
    image_texts: list[str] = []
    with zipfile.ZipFile(input_path) as archive:
        for name in sorted(archive.namelist()):
            if not name.startswith("ppt/media/") or name.endswith("/"):
                continue
            suffix = Path(name).suffix.lower()
            mime_type = image_mime_type(suffix)
            if mime_type is None:
                continue
            text = extractor.extract_text(archive.read(name), mime_type=mime_type)
            if text.strip():
                image_texts.append(text.strip())
    return image_texts


def extract_pptx_image_assets(input_path: Path, output_dir: Path, filename_prefix: str) -> list[ImageAsset]:
    return extract_zip_image_assets(input_path, "ppt/media/", output_dir, "assets", filename_prefix)


def ppt_source_text_with_images(text: str, image_texts: list[str]) -> str:
    parts = [text.strip()]
    for index, image_text in enumerate(image_texts, start=1):
        if image_text.strip():
            parts.append(f"图片文字 {index}\n{image_text.strip()}")
    return "\n\n".join(part for part in parts if part)


def plain_text_to_markdown(text: str) -> str:
    return tabular_text_to_markdown(text)


def append_image_assets(markdown: str, image_assets: list[ImageAsset]) -> str:
    blocks = image_asset_blocks(image_assets)
    if not blocks:
        return markdown
    return markdown.rstrip() + "\n\n" + "\n\n".join(blocks) + "\n"


def proofread_plain_text(text: str, proofreader: AIProofreader) -> tuple[str, list[str]]:
    paragraphs = text.split("\n\n")
    corrected_paragraphs: list[str] = []
    changes: list[str] = []
    for paragraph in paragraphs:
        if not paragraph.strip():
            corrected_paragraphs.append(paragraph)
            continue
        result = proofreader.proofread(paragraph)
        corrected_paragraphs.append(result.corrected_text)
        changes.extend(_format_changes(paragraph, result))
    return "\n\n".join(corrected_paragraphs), changes


def _format_changes(original: str, result: ProofreadResult) -> list[str]:
    if result.corrected_text == original:
        return []
    if result.changes:
        return result.changes
    return [f"{original} -> {result.corrected_text}"]
