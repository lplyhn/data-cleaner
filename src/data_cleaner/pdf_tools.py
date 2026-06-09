from __future__ import annotations

from io import BytesIO
from dataclasses import dataclass
from pathlib import Path

import pdfplumber
import pypdfium2 as pdfium

from .ai import AIProofreader, ImageTextExtractor, ProofreadResult
from .markdown import escape_plain_markdown_line, markdown_to_plain_text, tabular_text_to_markdown
from .media import ImageAsset, image_asset_blocks, safe_asset_name
from .text import compare_texts


@dataclass(frozen=True)
class PdfExtractionResult:
    text: str
    pages: int
    columns_detected: int
    image_texts: list[str]


@dataclass(frozen=True)
class PdfProcessResult:
    markdown_path: Path
    changes: list[str]
    extracted_text: str
    verification_ok: bool | None
    verification_message: str
    columns_detected: int
    images: int


def process_pdf_to_markdown(
    input_path: Path,
    output_path: Path,
    proofreader: AIProofreader,
    verify: bool = True,
    image_text_extractor: ImageTextExtractor | None = None,
    image_output_dir: Path | None = None,
    image_filename_prefix: str | None = None,
) -> PdfProcessResult:
    extraction = extract_pdf_text(input_path, image_text_extractor=image_text_extractor)
    image_assets = (
        extract_pdf_image_assets(input_path, image_output_dir, image_filename_prefix or input_path.stem)
        if image_output_dir is not None
        else []
    )
    source_text = pdf_source_text_with_images(extraction.text, extraction.image_texts)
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

    return PdfProcessResult(
        markdown_path=output_path,
        changes=changes,
        extracted_text=corrected_text,
        verification_ok=verification_ok,
        verification_message=verification_message,
        columns_detected=extraction.columns_detected,
        images=len(image_assets),
    )


def extract_pdf_text(input_path: Path, image_text_extractor: ImageTextExtractor | None = None) -> PdfExtractionResult:
    page_texts: list[str] = []
    max_columns = 1
    with pdfplumber.open(str(input_path)) as pdf:
        for page in pdf.pages:
            text, columns = extract_page_text_with_columns(page)
            page_texts.append(text)
            max_columns = max(max_columns, columns)
        pages = len(pdf.pages)
    image_texts = extract_pdf_page_image_texts(input_path, image_text_extractor) if image_text_extractor else []
    return PdfExtractionResult(
        text="\n\n".join(page_texts).strip(),
        pages=pages,
        columns_detected=max_columns,
        image_texts=image_texts,
    )


def extract_page_text_with_columns(page) -> tuple[str, int]:
    table_blocks = extract_page_table_blocks(page)
    words = page.extract_words(
        x_tolerance=2,
        y_tolerance=3,
        keep_blank_chars=False,
        use_text_flow=False,
    )
    if not words:
        return "\n\n".join(block["text"] for block in table_blocks).strip() or (page.extract_text() or "").strip(), 1

    if table_blocks:
        outside_words = [word for word in words if not _word_in_table(word, table_blocks)]
        text_blocks = words_to_positioned_text_blocks(outside_words)
        page_blocks = [
            {"top": block["top"], "left": block["left"], "text": block["text"]}
            for block in table_blocks
            if block["text"]
        ]
        page_blocks.extend(text_blocks)
        rendered = "\n\n".join(
            block["text"]
            for block in sorted(page_blocks, key=lambda item: (float(item["top"]), float(item["left"])))
            if block["text"]
        )
        return rendered.strip(), 1

    columns = split_words_into_columns(words, page.width)
    column_texts = [words_to_text(column_words) for column_words in columns]
    return "\n\n".join(text for text in column_texts if text).strip(), len(columns)


def extract_page_table_blocks(page) -> list[dict]:
    try:
        tables = page.find_tables()
    except Exception:
        tables = []

    blocks: list[dict] = []
    for table in tables:
        rows = table.extract()
        rendered_rows = []
        for row in rows:
            cells = [((cell or "").replace("\n", " ").strip()) for cell in row]
            if any(cells):
                rendered_rows.append("\t".join(cells))
        text = "\n".join(rendered_rows).strip()
        if text:
            x0, top, _x1, _bottom = table.bbox
            blocks.append({"bbox": table.bbox, "top": top, "left": x0, "text": text})
    return blocks


def words_to_positioned_text_blocks(words: list[dict]) -> list[dict]:
    lines = words_to_lines(words)
    return [{"top": top, "left": left, "text": text} for top, left, text in lines]


def split_words_into_columns(words: list[dict], page_width: float) -> list[list[dict]]:
    sorted_words = sorted(words, key=lambda word: (float(word["x0"]) + float(word["x1"])) / 2)
    centers = [(float(word["x0"]) + float(word["x1"])) / 2 for word in sorted_words]
    if len(centers) < 12:
        return [words]

    best_index = None
    best_gap = 0.0
    for index in range(len(centers) - 1):
        left_count = index + 1
        right_count = len(centers) - left_count
        if left_count < len(centers) * 0.2 or right_count < len(centers) * 0.2:
            continue
        gap = centers[index + 1] - centers[index]
        if gap > best_gap:
            best_gap = gap
            best_index = index

    if best_index is None or best_gap < page_width * 0.12:
        return [words]

    split_x = (centers[best_index] + centers[best_index + 1]) / 2
    left = [word for word in words if ((float(word["x0"]) + float(word["x1"])) / 2) <= split_x]
    right = [word for word in words if ((float(word["x0"]) + float(word["x1"])) / 2) > split_x]
    if not left or not right:
        return [words]
    return [left, right]


def words_to_text(words: list[dict]) -> str:
    return "\n".join(text for _top, _left, text in words_to_lines(words))


def words_to_lines(words: list[dict]) -> list[tuple[float, float, str]]:
    lines: list[list[dict]] = []
    for word in sorted(words, key=lambda item: (float(item["top"]), float(item["x0"]))):
        if not lines:
            lines.append([word])
            continue
        previous_top = sum(float(item["top"]) for item in lines[-1]) / len(lines[-1])
        if abs(float(word["top"]) - previous_top) <= 4:
            lines[-1].append(word)
        else:
            lines.append([word])

    rendered_lines: list[tuple[float, float, str]] = []
    for line in lines:
        sorted_line = sorted(line, key=lambda item: float(item["x0"]))
        top = min(float(word["top"]) for word in sorted_line)
        left = min(float(word["x0"]) for word in sorted_line)
        text = " ".join(str(word["text"]) for word in sorted_line)
        rendered_lines.append((top, left, text))
    return rendered_lines


def _word_in_table(word: dict, table_blocks: list[dict]) -> bool:
    word_x = (float(word["x0"]) + float(word["x1"])) / 2
    word_y = (float(word["top"]) + float(word["bottom"])) / 2
    for block in table_blocks:
        x0, top, x1, bottom = block["bbox"]
        if float(x0) <= word_x <= float(x1) and float(top) <= word_y <= float(bottom):
            return True
    return False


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


def plain_text_to_markdown(text: str) -> str:
    return tabular_text_to_markdown(text)


def extract_pdf_page_image_texts(input_path: Path, extractor: ImageTextExtractor) -> list[str]:
    document = pdfium.PdfDocument(str(input_path))
    image_texts: list[str] = []
    try:
        for index in range(len(document)):
            page = document[index]
            bitmap = page.render(scale=2).to_pil()
            stream = BytesIO()
            bitmap.save(stream, format="PNG")
            text = extractor.extract_text(stream.getvalue(), mime_type="image/png")
            if text.strip():
                image_texts.append(text.strip())
    finally:
        document.close()
    return image_texts


def extract_pdf_image_assets(input_path: Path, output_dir: Path, filename_prefix: str) -> list[ImageAsset]:
    output_dir.mkdir(parents=True, exist_ok=True)
    image_assets: list[ImageAsset] = []
    safe_prefix = safe_asset_name(filename_prefix)
    document = pdfium.PdfDocument(str(input_path))
    try:
        with pdfplumber.open(str(input_path)) as pdf:
            for page_index, plumber_page in enumerate(pdf.pages):
                page_images = list(getattr(plumber_page, "images", []) or [])
                if not page_images:
                    continue
                pdfium_page = document[page_index]
                scale = 2
                bitmap = pdfium_page.render(scale=scale).to_pil()
                for page_image in page_images:
                    crop_box = _pdf_image_crop_box(page_image, scale, bitmap.size)
                    if crop_box is None:
                        continue
                    cropped = bitmap.crop(crop_box)
                    if cropped.width < 2 or cropped.height < 2:
                        continue
                    index = len(image_assets) + 1
                    filename = f"{safe_prefix}-image-{index:03d}.png"
                    cropped.save(output_dir / filename, format="PNG")
                    image_assets.append(ImageAsset(label=f"原图 {index}", relative_path=f"assets/{filename}"))
    finally:
        document.close()
    return image_assets


def _pdf_image_crop_box(page_image: dict, scale: int, bitmap_size: tuple[int, int]) -> tuple[int, int, int, int] | None:
    try:
        left = int(float(page_image["x0"]) * scale)
        top = int(float(page_image["top"]) * scale)
        right = int(float(page_image["x1"]) * scale)
        bottom = int(float(page_image["bottom"]) * scale)
    except (KeyError, TypeError, ValueError):
        return None

    width, height = bitmap_size
    left = max(0, min(left, width))
    right = max(0, min(right, width))
    top = max(0, min(top, height))
    bottom = max(0, min(bottom, height))
    if right <= left or bottom <= top:
        return None
    return (left, top, right, bottom)


def pdf_source_text_with_images(text: str, image_texts: list[str]) -> str:
    parts = [text.strip()]
    for index, image_text in enumerate(image_texts, start=1):
        if image_text.strip():
            parts.append(f"图片文字 {index}\n{image_text.strip()}")
    return "\n\n".join(part for part in parts if part)


def image_text_blocks(image_texts: list[str]) -> list[str]:
    blocks: list[str] = []
    for index, text in enumerate(image_texts, start=1):
        if not text.strip():
            continue
        blocks.append(f"图片文字 {index}")
        blocks.extend(escape_plain_markdown_line(line) for line in text.strip().splitlines())
    return blocks


def append_image_assets(markdown: str, image_assets: list[ImageAsset]) -> str:
    blocks = image_asset_blocks(image_assets)
    if not blocks:
        return markdown
    return markdown.rstrip() + "\n\n" + "\n\n".join(blocks) + "\n"


def _format_changes(original: str, result: ProofreadResult) -> list[str]:
    if result.corrected_text == original:
        return []
    if result.changes:
        return result.changes
    return [f"{original} -> {result.corrected_text}"]
