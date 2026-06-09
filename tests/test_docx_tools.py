from pathlib import Path

from docx import Document
from PIL import Image

from data_cleaner.ai import ImageTextExtractor, ProofreadResult
from data_cleaner.docx_tools import (
    AIProofreader,
    convert_docx_to_markdown,
    docx_source_text_with_images,
    docx_to_markdown,
    extract_docx_image_texts,
    normalize_docx,
    proofread_docx,
    verify_docx_markdown,
)


class FakeProofreader(AIProofreader):
    def proofread(self, text: str) -> ProofreadResult:
        return ProofreadResult(corrected_text=text.replace("错字", "措辞"), changes=["错字 -> 措辞"])


class FakeImageTextExtractor(ImageTextExtractor):
    def extract_text(self, image_bytes: bytes, mime_type: str = "image/png") -> str:
        return "图片里的文字"


def make_png(path: Path) -> None:
    image = Image.new("RGB", (80, 30), color="white")
    image.save(path)


def make_docx(path: Path) -> None:
    document = Document()
    document.add_heading("标题", level=1)
    document.add_paragraph("ＡＢＣ　错字")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "列1"
    table.cell(0, 1).text = "列2"
    table.cell(1, 0).text = "甲"
    table.cell(1, 1).text = "乙"
    document.save(path)


def test_normalize_convert_and_verify_round_trip(tmp_path: Path) -> None:
    source = tmp_path / "source.docx"
    normalized = tmp_path / "normalized.docx"
    markdown = tmp_path / "out.md"
    make_docx(source)

    normalize_docx(source, normalized)
    convert_docx_to_markdown(normalized, markdown)
    verification = verify_docx_markdown(normalized, markdown)

    assert verification.ok, verification.message
    assert "ABC 错字" in markdown.read_text(encoding="utf-8")


def test_proofread_docx_changes_text(tmp_path: Path) -> None:
    source = tmp_path / "source.docx"
    output = tmp_path / "proofread.docx"
    make_docx(source)

    changes = proofread_docx(source, output, FakeProofreader())
    text = "\n".join(paragraph.text for paragraph in Document(output).paragraphs)

    assert changes == ["错字 -> 措辞"]
    assert "措辞" in text


def test_plain_numbered_paragraph_is_not_lost_in_markdown_verification(tmp_path: Path) -> None:
    source = tmp_path / "source.docx"
    markdown = tmp_path / "out.md"
    document = Document()
    document.add_paragraph("1. 形象类比(开车)")
    document.save(source)

    convert_docx_to_markdown(source, markdown)
    verification = verify_docx_markdown(source, markdown)

    assert verification.ok, verification.message
    assert r"1\. 形象类比(开车)" in markdown.read_text(encoding="utf-8")


def test_docx_image_text_is_appended_to_markdown(tmp_path: Path) -> None:
    source = tmp_path / "image.docx"
    image_path = tmp_path / "image.png"
    make_png(image_path)
    document = Document()
    document.add_paragraph("正文")
    document.add_picture(str(image_path))
    document.save(source)

    image_texts = extract_docx_image_texts(source, FakeImageTextExtractor())
    markdown = docx_to_markdown(source, image_texts=image_texts)
    source_text = docx_source_text_with_images(source, image_texts)

    assert image_texts == ["图片里的文字"]
    assert "图片文字 1" in markdown
    assert "图片里的文字" in markdown
    assert "图片里的文字" in source_text
